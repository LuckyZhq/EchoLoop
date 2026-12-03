"""Offline MDX dictionary lookups: a thin, safety-reviewed wrapper around mdict-utils.

Loads one or more user-imported MDX files and answers lookups. Deliberately narrow in
scope (P0): exact key match (with case-insensitive fallback) only, no prefix search,
no word-form lemmatization (ECDICT in dictionary.py already does that), no MDD/resource
serving yet. See docs/EchoLoop_udict_implementation_reference.md for the udict behaviors
this intentionally does NOT copy (unsandboxed iframe, path-unsafe resource lookup, etc).

Each entry's HTML is sanitized server-side (see sanitize_mdx_html) before it ever reaches
a caller, and the frontend additionally renders it inside a sandboxed, scriptless iframe.

Memory: only each dictionary's key list is kept resident (strings only). Entry HTML is
decompressed on demand per lookup via mdict_utils' own record-block reader and kept only
in a small bounded LRU cache - never the full word->HTML index.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import struct
import sys
import tempfile
import threading
import types
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

try:
    import lzo as _unused_lzo  # noqa: F401 - just checking whether the real binding exists
except ImportError:
    # mdict-utils wants the old `lzo` C extension (python-lzo), which has no Windows wheel
    # and needs a local LZO source tree to build. `lzallright` ships prebuilt wheels and
    # implements the same LZO1X algorithm, so we shim its API onto the `lzo` module name
    # mdict-utils imports, matching python-lzo's decompress(data) -> bytes contract (the
    # leading 0xf0 + big-endian uint32 is python-lzo's own "safe decompress" size header).
    try:
        from lzallright import LZOCompressor as _LZOCompressor

        def _shim_decompress(data: bytes, *_args, **_kwargs) -> bytes:
            if data[:1] == b"\xf0":
                size = struct.unpack(">I", data[1:5])[0]
                return _LZOCompressor.decompress(data[5:], output_size_hint=size)
            return _LZOCompressor.decompress(data)

        _shim = types.ModuleType("lzo")
        _shim.decompress = _shim_decompress
        sys.modules["lzo"] = _shim
    except ImportError:
        pass  # neither available; MDX() will raise "LZO compression is not supported" if needed

from bs4 import BeautifulSoup, NavigableString
from mdict_utils.reader import MDX, get_record
from mdict_utils.base import readmdict as _readmdict

# The reader may already have been imported before this module installed the shim.
if _readmdict.lzo is None:
    _readmdict.lzo = sys.modules.get("lzo")

from .config import DATA_DIR

CONFIG_PATH = DATA_DIR / "mdx_dictionaries.json"  # legacy low-level registration helpers
FIXED_LDOCE_ID = "ldoce"
FIXED_LDOCE_NAME = "朗文当代英语词典英汉双解词典"
FIXED_LDOCE_PATH = DATA_DIR / "dictionary" / "朗文当代英语词典英汉双解词典.mdx"


def fixed_config() -> list[dict]:
    """The application supports exactly one locally supplied LDOCE dictionary."""
    return [{"id": FIXED_LDOCE_ID, "name": FIXED_LDOCE_NAME,
             "path": str(FIXED_LDOCE_PATH), "enabled": True}]

_config_lock = Lock()

MAX_DICTIONARIES = 20
MAX_ENTRY_HTML = 200_000  # guard against a pathological single record
_CACHE_MAX_ENTRIES = 128
_CACHE_MAX_BYTES = 4 * 1024 * 1024


def load_config() -> list[dict]:
    """Saved dictionary registrations: [{id, name, path, enabled}]. Missing/corrupt file -> empty list."""
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("path"), str):
            out.append({
                "id": item["id"],
                "name": item.get("name") if isinstance(item.get("name"), str) else "",
                "path": item["path"],
                "enabled": bool(item.get("enabled", True)),
            })
    return out


def save_config(entries: list[dict]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".mdx-dicts-", dir=CONFIG_PATH.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(entries, file, ensure_ascii=False, indent=2)
        os.replace(name, CONFIG_PATH)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def choose_dictionary_file() -> str:
    """Open the native picker on a child process's main thread; empty means cancel."""
    script = """\
import tkinter as tk
from tkinter import filedialog
root = tk.Tk()
try:
    root.withdraw()
    root.attributes('-topmost', True)
    print(filedialog.askopenfilename(parent=root, title='选择 MDX 词典',
          filetypes=[('MDX 词典', '*.mdx')]) or '', end='')
finally:
    root.destroy()
"""
    try:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", script], capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False,
        )
    except OSError as error:
        raise ValueError("无法打开文件选择窗口，请确认本机桌面和 Python 的 Tk 支持可用。") from error
    if result.returncode:
        raise ValueError("无法打开文件选择窗口，请确认本机桌面和 Python 的 Tk 支持可用。")
    return result.stdout


def normalize_path(raw: str) -> Path:
    """Strip whitespace and the quotes Windows' "Copy as path" adds, then resolve."""
    cleaned = raw.strip().strip("\"'").strip()
    return Path(cleaned).expanduser().resolve()


def _compare_key(path: Path) -> str:
    """Case/separator-insensitive comparison key for de-duplication (Windows paths)."""
    return os.path.normcase(str(path))


def _add_dictionary_locked(entries: list[dict], path_str: str, name: str | None) -> list[dict]:
    if len(entries) >= MAX_DICTIONARIES:
        raise ValueError(f"最多只能添加 {MAX_DICTIONARIES} 部词典。")
    path = normalize_path(path_str)
    if not path.is_file():
        raise ValueError("请选择一个有效的 .mdx 文件。")
    if path.suffix.lower() != ".mdx":
        raise ValueError("请选择 .mdx 格式的词典文件。")
    compare = _compare_key(path)
    if any(_compare_key(normalize_path(e["path"])) == compare for e in entries):
        raise ValueError("这个词典已经添加过了。")
    try:
        MDX(str(path))
    except Exception as error:  # noqa: BLE001 - any failure means an unreadable/corrupt file
        raise ValueError("无法读取该 MDX 文件，文件可能已损坏或格式不受支持。") from error
    import uuid

    final_name = (name or "").strip()[:200] or path.stem
    entries = [*entries, {"id": uuid.uuid4().hex, "name": final_name, "path": str(path), "enabled": True}]
    return entries


def add_dictionary(path_str: str, name: str | None = None) -> list[dict]:
    """Atomically append a dictionary registration. Raises ValueError on any validation failure."""
    with _config_lock:
        entries = load_config()
        entries = _add_dictionary_locked(entries, path_str, name)
        save_config(entries)
        return entries


def remove_dictionary(dict_id: str) -> list[dict]:
    with _config_lock:
        entries = [e for e in load_config() if e["id"] != dict_id]
        save_config(entries)
        return entries


def toggle_dictionary(dict_id: str, enabled: bool) -> list[dict]:
    with _config_lock:
        entries = load_config()
        for e in entries:
            if e["id"] == dict_id:
                e["enabled"] = bool(enabled)
        save_config(entries)
        return entries


@dataclass
class MdxEntry:
    dictionary_id: str
    dictionary_name: str
    key_text: str
    html: str


# ------------------------------------------------------------------ HTML sanitization

_DANGEROUS_TAGS = (
    "script", "iframe", "frame", "frameset", "object", "embed", "applet", "base", "meta",
    "link", "form", "input", "button", "textarea", "select", "noscript", "template",
    "audio", "video", "source", "svg",
)
_URL_ATTRS = ("href", "src", "action", "poster", "data-src")
_OTHER_RESOURCE_ATTRS = {"srcset", "imagesrcset", "background", "ping", "cite", "longdesc", "usemap", "data", "archive", "codebase", "manifest", "profile"}
_CSS_URL_ANY_RE = re.compile(r"url\(\s*(['\"]?)\s*([^)'\"]*)\1\s*\)", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r"@import\b[^;]*;?", re.IGNORECASE)


_CONTROL_WS_RE = re.compile(r"[\x00-\x20\x7f]+")
_SAFE_DATA_IMAGE_RE = re.compile(r"data:image/(?:png|jpeg|jpg|gif|webp);base64,[a-z0-9+/]*={0,2}", re.IGNORECASE)
_PHONETIC_FONT_RE = re.compile(r"(?:kingsoft\s*phonetic|ksphonet|phonetic)", re.IGNORECASE)
_PUA_RE = re.compile(r"[\uE000-\uF8FF]+")
_BULL_ATTACHED_RE = re.compile(r"(\S)\s*◉\s*(\S)")
_HEX_COLOR_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$", re.IGNORECASE)
_RGB_COLOR_RE = re.compile(r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*[\d.]+)?\s*\)$", re.IGNORECASE)

_KSP_MAP = str.maketrans({
    "5": "ˈ",
    "7": "ˌ",
    "9": "ˌ",
    ":": "ː",
    "A": "æ",
    "B": "ɑː",
    "C": "ɒ",
    "E": "ə",
    "F": "ʃ",
    "I": "ɪ",
    "J": "ʊ",
    "L": "ɝ",
    "N": "ŋ",
    "Q": "ʌ",
    "R": "ɔː",
    "T": "ð",
    "U": "ʊ",
    "V": "ʒ",
    "W": "θ",
    "Z": "ɛ",
    "[": "ɚ",
    "\\": "ɜ",
    "^": "ɡ",
})
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LDOCE_SUP_RE = re.compile(r"[¹²³⁴⁵⁶⁷⁸⁹⁰]+$")
_LDOCE_SENSE_NUM_RE = re.compile(r"^\s*(\d+\.)\s*$")
_LDOCE_SUBSENSE_RE = re.compile(r"^\s*([a-z]\.)\s*$")
_LDOCE_GRAM_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_LDOCE_BOX_RE = re.compile(r"^\s*【([^】]+)】\s*$")

_NAMED_COLORS = {
    "blue": "mdx-c-accent",
    "navy": "mdx-c-accent",
    "darkblue": "mdx-c-accent",
    "mediumblue": "mdx-c-accent",
    "royalblue": "mdx-c-accent",
    "dodgerblue": "mdx-c-accent",
    "deepskyblue": "mdx-c-accent",
    "steelblue": "mdx-c-accent",
    "cornflowerblue": "mdx-c-accent",
    "slateblue": "mdx-c-accent",
    "midnightblue": "mdx-c-accent",
    "cadetblue": "mdx-c-accent",
    "skyblue": "mdx-c-accent",
    "red": "mdx-c-pos",
    "darkred": "mdx-c-pos",
    "crimson": "mdx-c-pos",
    "firebrick": "mdx-c-pos",
    "maroon": "mdx-c-pos",
    "indianred": "mdx-c-pos",
    "brown": "mdx-c-pos",
    "tomato": "mdx-c-pos",
    "orangered": "mdx-c-pos",
    "coral": "mdx-c-pos",
    "salmon": "mdx-c-pos",
    "teal": "mdx-c-phonetic",
    "darkcyan": "mdx-c-phonetic",
    "cyan": "mdx-c-phonetic",
    "aqua": "mdx-c-phonetic",
    "darkturquoise": "mdx-c-phonetic",
    "lightseagreen": "mdx-c-phonetic",
    "mediumturquoise": "mdx-c-phonetic",
    "green": "mdx-c-cn",
    "darkgreen": "mdx-c-cn",
    "forestgreen": "mdx-c-cn",
    "seagreen": "mdx-c-cn",
    "mediumseagreen": "mdx-c-cn",
    "limegreen": "mdx-c-cn",
    "lime": "mdx-c-cn",
    "olive": "mdx-c-cn",
    "olivedrab": "mdx-c-cn",
    "darkolivegreen": "mdx-c-cn",
    "orange": "mdx-c-gram",
    "darkorange": "mdx-c-gram",
    "gold": "mdx-c-gram",
    "goldenrod": "mdx-c-gram",
    "darkgoldenrod": "mdx-c-gram",
    "chocolate": "mdx-c-gram",
    "sienna": "mdx-c-gram",
    "saddlebrown": "mdx-c-gram",
    "peru": "mdx-c-gram",
    "purple": "mdx-c-gram",
    "darkmagenta": "mdx-c-gram",
    "magenta": "mdx-c-gram",
    "fuchsia": "mdx-c-gram",
    "violet": "mdx-c-gram",
    "darkviolet": "mdx-c-gram",
    "blueviolet": "mdx-c-gram",
    "indigo": "mdx-c-gram",
    "plum": "mdx-c-gram",
    "orchid": "mdx-c-gram",
    "mediumorchid": "mdx-c-gram",
    "mediumpurple": "mdx-c-gram",
    "gray": "mdx-c-muted",
    "grey": "mdx-c-muted",
    "darkgray": "mdx-c-muted",
    "darkgrey": "mdx-c-muted",
    "dimgray": "mdx-c-muted",
    "dimgrey": "mdx-c-muted",
    "silver": "mdx-c-muted",
    "lightgray": "mdx-c-muted",
    "lightgrey": "mdx-c-muted",
    "black": None,
    "white": None,
    "windowtext": None,
}


def _parse_rgb_color(value: str) -> tuple[int, int, int] | None:
    hex_match = _HEX_COLOR_RE.fullmatch(value)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)
    rgb_match = _RGB_COLOR_RE.fullmatch(value)
    if rgb_match:
        return tuple(min(255, int(part)) for part in rgb_match.groups())  # type: ignore[return-value]
    return None


def _classify_legacy_color(raw_color: str, *, is_phonetic: bool = False) -> str | None:
    """Map harsh legacy dictionary colors to soft semantic CSS classes."""
    val = re.sub(r"\s*!important\s*$", "", raw_color.strip(), flags=re.IGNORECASE).strip().lower()
    if not val:
        return None
    if val in _NAMED_COLORS:
        mapped = _NAMED_COLORS[val]
        if is_phonetic and mapped == "mdx-c-cn":
            return "mdx-c-phonetic"
        return mapped
    rgb = _parse_rgb_color(val)
    if rgb is None:
        return None
    r, g, b = rgb
    max_c, min_c = max(r, g, b), min(r, g, b)
    if max_c - min_c <= 20:
        if max_c <= 55 or min_c >= 220:
            return None
        return "mdx-c-muted"
    if b >= r + 30 and b >= g + 15:
        return "mdx-c-accent"
    if g >= 90 and b >= 90 and r < min(g, b) - 25 and abs(g - b) <= 60:
        return "mdx-c-phonetic"
    if g == max_c and g > r + 20 and g >= b + 15:
        return "mdx-c-phonetic" if is_phonetic else "mdx-c-cn"
    if r == max_c and g >= 60 and g >= b + 35 and (g / max(r, 1)) >= 0.25:
        return "mdx-c-gram"
    if r == max_c and r > g + 35 and r > b + 35:
        return "mdx-c-pos"
    if r >= 90 and b >= 90 and g < min(r, b) - 20:
        return "mdx-c-gram"
    return "mdx-c-accent" if b == max_c else "mdx-c-gram"


def _is_plain_color_value(value: str) -> bool:
    val = re.sub(r"\s*!important\s*$", "", value.strip(), flags=re.IGNORECASE).strip().lower()
    return val in _NAMED_COLORS or _parse_rgb_color(val) is not None


def _add_classes(tag, classes: list[str]) -> None:
    if not classes:
        return
    existing = tag.attrs.get("class")
    if isinstance(existing, str):
        current = existing.split()
    elif isinstance(existing, list):
        current = list(existing)
    else:
        current = []
    for cls in classes:
        if cls and cls not in current:
            current.append(cls)
    if current:
        tag.attrs["class"] = current


def _sanitize_inline_style(style_text: str, *, is_phonetic: bool = False) -> tuple[str, list[str], bool]:
    cleaned = _clean_css_text(style_text)
    if not cleaned:
        return "", [], is_phonetic
    decls: list[tuple[str, str]] = []
    detected_phonetic = is_phonetic
    for part in cleaned.split(";"):
        if ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop_l = prop.strip().lower()
        val_s = val.strip()
        if not prop_l or not val_s:
            continue
        if prop_l == "font-family" and _PHONETIC_FONT_RE.search(val_s):
            detected_phonetic = True
            continue
        decls.append((prop_l, val_s))

    kept: list[str] = []
    classes: list[str] = []
    for prop_l, val_s in decls:
        if prop_l == "color":
            cls = _classify_legacy_color(val_s, is_phonetic=detected_phonetic)
            if cls:
                classes.append(cls)
            continue
        if prop_l in ("background", "background-color") and _is_plain_color_value(val_s):
            continue
        kept.append(f"{prop_l}: {val_s}")
    return "; ".join(kept), classes, detected_phonetic


def _convert_ksp_text(text: str) -> str:
    converted = text.translate(_KSP_MAP)
    return re.sub(r"ː{2,}", "ː", converted)


def _clean_dictionary_text(text: str, *, keep_ldoce_bullets: bool = False) -> str:
    def _strip_pua_match(match: re.Match) -> str:
        start, end = match.span()
        left_non_ws = start > 0 and not text[start - 1].isspace()
        right_non_ws = end < len(text) and not text[end].isspace()
        return " " if (left_non_ws and right_non_ws) else ""

    cleaned = _PUA_RE.sub(_strip_pua_match, text)
    if "◉" in cleaned:
        cleaned = _BULL_ATTACHED_RE.sub(r"\1 · \2", cleaned)
        cleaned = re.sub(r"◉\s*", "· ", cleaned)
    if not keep_ldoce_bullets:
        cleaned = cleaned.replace("◙", "").replace("◘", "")
    if cleaned != text:
        cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned


def _clean_url_attr(attr_name: str, value: str) -> str | None:
    """Return the attribute value if it is safe to keep, else None (strip the attribute).

    Strict allowlist: strips ASCII control/whitespace characters before judging the scheme
    (so "java\\tscript:" can't sneak past a naive prefix check), then allows only a safe
    base64 image data URI on `src`; every other href/src/action/poster/data-src - remote,
    javascript:/vbscript:, data:image/svg+xml, file://, sound://, entry://, or a local
    relative path - is stripped, leaving only the tag's visible text.
    """
    collapsed = _CONTROL_WS_RE.sub("", value)
    if attr_name == "src" and _SAFE_DATA_IMAGE_RE.fullmatch(collapsed):
        return collapsed
    return None


def _clean_css_text(css: str) -> str:
    # CSS escapes can spell url/import without their literal characters. Dropping that
    # stylesheet avoids guessing at CSS tokenization; ordinary formatting is preserved.
    if "\\" in css:
        return ""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    css = _CSS_IMPORT_RE.sub("", css)

    def _keep_or_blank(match: re.Match) -> str:
        url = match.group(2).strip()
        return match.group(0) if _SAFE_DATA_IMAGE_RE.fullmatch(url) else "url()"

    return _CSS_URL_ANY_RE.sub(_keep_or_blank, css)


def sanitize_mdx_html(raw_html: str, *, force_ldoce: bool = False) -> str:
    """Server-side allowlist-style sanitizer for untrusted dictionary HTML.

    Never relies on regex alone to decide what is dangerous for tag removal - uses a real
    parser (BeautifulSoup/html.parser) so nested/obfuscated markup can't slip through.
    """
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")

    for tag_name in _DANGEROUS_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    phonetic_tag_ids: set[int] = set()
    non_phonetic_override_ids: set[int] = set()

    for tag in soup.find_all(True):
        is_phonetic = False
        has_explicit_font = False
        pending_color_values: list[str] = []

        for attr in list(tag.attrs.keys()):
            lower_attr = attr.lower()
            if lower_attr.startswith("on") or lower_attr in ("srcdoc", "formaction", "xlink:href") or lower_attr in _OTHER_RESOURCE_ATTRS:
                del tag.attrs[attr]
                continue
            if lower_attr in _URL_ATTRS:
                value = tag.attrs[attr]
                if isinstance(value, list):
                    value = " ".join(value)
                cleaned = _clean_url_attr(lower_attr, value)
                if cleaned is None:
                    del tag.attrs[attr]
                else:
                    tag.attrs[attr] = cleaned
                continue
            if lower_attr == "face":
                value = tag.attrs.pop(attr)
                if isinstance(value, list):
                    value = " ".join(value)
                has_explicit_font = True
                if _PHONETIC_FONT_RE.search(value):
                    is_phonetic = True
                continue
            if lower_attr == "bgcolor":
                del tag.attrs[attr]
                continue
            if lower_attr == "color":
                value = tag.attrs.pop(attr)
                if isinstance(value, list):
                    value = " ".join(value)
                if tag.name != "hr":
                    pending_color_values.append(value)
                continue

        if "style" in tag.attrs:
            value = tag.attrs["style"]
            if isinstance(value, list):
                value = " ".join(value)
            new_style, style_classes, detected_phonetic = _sanitize_inline_style(value, is_phonetic=is_phonetic)
            if detected_phonetic:
                is_phonetic = True
                has_explicit_font = True
            elif re.search(r"\bfont-family\s*:", value, re.IGNORECASE):
                has_explicit_font = True
            _add_classes(tag, style_classes)
            if new_style:
                tag.attrs["style"] = new_style
            else:
                del tag.attrs["style"]

        for raw_color in pending_color_values:
            cls = _classify_legacy_color(raw_color, is_phonetic=is_phonetic)
            if cls:
                _add_classes(tag, [cls])

        if is_phonetic:
            _add_classes(tag, ["mdx-ipa"])
            phonetic_tag_ids.add(id(tag))
        elif has_explicit_font:
            non_phonetic_override_ids.add(id(tag))

        for attr in ("size", "noshade"):
            if attr in tag.attrs and tag.name in ("font", "hr"):
                del tag.attrs[attr]

        if tag.name == "style":
            text = tag.get_text()
            tag.clear()
            if text:
                tag.append(_clean_css_text(text))

    raw_text_snapshot = soup.get_text()
    is_ldoce = (
        force_ldoce
        or "◙" in raw_text_snapshot
        or "◘" in raw_text_snapshot
        or ("»" in raw_text_snapshot and any(_LDOCE_SENSE_NUM_RE.match(b.get_text()) for b in soup.find_all("b")))
    )

    for node in list(soup.descendants):
        if type(node) is not NavigableString:
            continue
        if node.parent and node.parent.name == "style":
            continue
        in_phonetic = False
        parent = node.parent
        while parent is not None and parent is not soup:
            pid = id(parent)
            if pid in phonetic_tag_ids:
                in_phonetic = True
                break
            if pid in non_phonetic_override_ids:
                break
            parent = parent.parent
        original = str(node)
        updated = _convert_ksp_text(original) if in_phonetic else original
        updated = _clean_dictionary_text(updated, keep_ldoce_bullets=is_ldoce)
        if updated != original:
            node.replace_with(NavigableString(updated))

    if is_ldoce:
        _structure_ldoce_soup(soup)
        _fold_ldoce_groups(soup)

    if len(str(soup)) <= MAX_ENTRY_HTML:
        return str(soup)
    return _truncate_safely(soup)


def _node_text(node) -> str:
    return node.get_text() if hasattr(node, "get_text") else str(node)


def _lines_text(nodes: list) -> str:
    return "".join(_node_text(n) for n in nodes).replace("\xa0", " ").strip()


def _strip_leading_prefix(nodes: list, prefix_chars: str) -> None:
    for node in nodes:
        if type(node) is NavigableString:
            s = str(node).lstrip(" \t\r\n\xa0")
            for ch in prefix_chars:
                if s.startswith(ch):
                    s = s[len(ch):].lstrip(" \t\r\n\xa0")
            node.replace_with(NavigableString(s))
            if s:
                return
        elif hasattr(node, "descendants"):
            for desc in node.descendants:
                if type(desc) is NavigableString and str(desc).strip(" \t\r\n\xa0"):
                    s = str(desc).lstrip(" \t\r\n\xa0")
                    for ch in prefix_chars:
                        if s.startswith(ch):
                            s = s[len(ch):].lstrip(" \t\r\n\xa0")
                    desc.replace_with(NavigableString(s))
                    return


def _strip_node_inline_styles(nodes: list) -> None:
    for n in nodes:
        if not hasattr(n, "attrs"):
            continue
        if "style" in n.attrs:
            del n.attrs["style"]
        for child in n.find_all(True):
            if "style" in child.attrs:
                del child.attrs["style"]


def _format_gram_text(raw: str) -> str:
    inner = raw.strip()[1:-1]
    parts = [p.strip() for p in inner.split(",") if p.strip()]
    return "[" + ", ".join(parts) + "]"


def _structure_ldoce_soup(soup: BeautifulSoup) -> None:
    """Group flat <br>-separated LDOCE HTML into clean semantic sections while preserving
    all text, links, and sanitized safety boundaries."""
    items: list[tuple[str, object]] = []
    current: list = []

    def flush() -> None:
        nonlocal current
        if current:
            if _lines_text(current):
                items.append(("line", current))
            current = []

    for child in list(soup.contents):
        child.extract()
        name = getattr(child, "name", None)
        if name == "br":
            flush()
        elif name == "hr":
            flush()
            items.append(("hr", child))
        elif name in ("div", "p"):
            flush()
            items.append(("block", child))
        else:
            current.append(child)
    flush()

    new_children: list = []
    current_sense = None
    current_sense_body = None
    current_group = None  # ("patterns" | "examples", container_tag, last_item_tag)
    primary_head_done = False

    def close_group() -> None:
        nonlocal current_group
        current_group = None

    def close_sense() -> None:
        nonlocal current_sense, current_sense_body
        close_group()
        current_sense = None
        current_sense_body = None

    def append_block(tag) -> None:
        if current_sense_body is not None:
            current_sense_body.append(tag)
        elif current_sense is not None:
            current_sense.append(tag)
        else:
            new_children.append(tag)

    def make_head_block(head_nodes: list, is_primary: bool) -> object:
        block = soup.new_tag("div")
        classes = ["ldoce-head"]
        if is_primary:
            classes.append("ldoce-head-primary")
        block["class"] = classes
        word_el = soup.new_tag("span")
        word_el["class"] = ["ldoce-head-word"]
        phon_el = soup.new_tag("span")
        phon_el["class"] = ["ldoce-head-phon"]

        # Extract plain headword + phonetic strings for outer deduplication matching.
        raw_head_text = ""
        phon_parts: list[str] = []
        in_phon = False
        for n in head_nodes:
            _strip_node_inline_styles([n])
            txt = _node_text(n)
            if getattr(n, "name", None) in ("font", "span") and "mdx-ipa" in (n.attrs.get("class") or []):
                in_phon = True
                phon_parts.append(txt.strip())
                phon_el.append(n)
            elif "/" in txt or in_phon:
                in_phon = True
                phon_el.append(n)
            else:
                if not raw_head_text and txt.strip():
                    raw_head_text = txt.strip()
                word_el.append(n)

        norm_word = _LDOCE_SUP_RE.sub("", word_el.get_text().replace("∙", "").replace("·", "").strip())
        if norm_word:
            block["data-mdx-headword"] = norm_word
        if phon_parts:
            block["data-mdx-phonetic"] = " ; ".join(p for p in phon_parts if p)
        if word_el.contents:
            block.append(word_el)
        if phon_el.contents and phon_el.get_text().strip(" /;"):
            block.append(phon_el)
        return block

    idx = 0
    while idx < len(items):
        kind, payload = items[idx]

        if kind == "hr":
            # Look ahead: if next line is syllable-headword + phonetic, merge preceding word-only line + hr + next line
            prev_is_word_only = (
                new_children
                and getattr(new_children[-1], "name", None) == "div"
                and "ldoce-line" in (new_children[-1].attrs.get("class") or [])
                and len(new_children[-1].get_text().strip().split()) <= 2
            )
            has_next_head = idx + 1 < len(items) and items[idx + 1][0] == "line"
            if has_next_head:
                next_nodes = items[idx + 1][1]  # type: ignore[assignment]
                next_text = _lines_text(next_nodes)
                if "/" in next_text or "∙" in next_text or any(
                    hasattr(n, "attrs") and "mdx-ipa" in (n.attrs.get("class") or []) for n in next_nodes
                ):
                    close_sense()
                    if prev_is_word_only:
                        new_children.pop()
                    elif primary_head_done:
                        sep = soup.new_tag("hr")
                        sep["class"] = ["ldoce-homograph-sep"]
                        new_children.append(sep)
                    head_block = make_head_block(next_nodes, not primary_head_done)
                    primary_head_done = True
                    new_children.append(head_block)
                    idx += 2
                    continue
            idx += 1
            continue

        if kind == "block":
            close_sense()
            txt = payload.get_text().strip()  # type: ignore[attr-defined]
            box_m = _LDOCE_BOX_RE.match(txt)
            if box_m:
                box = soup.new_tag("div")
                box["class"] = ["ldoce-box-title"]
                box.string = box_m.group(1).strip()
                new_children.append(box)
            else:
                _strip_node_inline_styles([payload])
                new_children.append(payload)
            idx += 1
            continue

        nodes: list = payload  # type: ignore[assignment]
        text = _lines_text(nodes)

        # 1) POS or Phrasal Verb line: starts with ◙ or ◘
        if text.startswith("◙") or text.startswith("◘"):
            is_phrv = text.startswith("◘")
            close_sense()
            _strip_leading_prefix(nodes, "◙◘")
            row = soup.new_tag("div")
            row["class"] = ["ldoce-pos-row", "is-phrv"] if is_phrv else ["ldoce-pos-row"]
            pos_done = False
            extra = soup.new_tag("span")
            extra["class"] = ["ldoce-pos-extra"]
            for n in nodes:
                _strip_node_inline_styles([n])
                if hasattr(n, "name") and not n.get_text().strip():
                    continue
                if not pos_done and getattr(n, "name", None) in ("b", "font", "span"):
                    t = n.get_text().strip()
                    if t:
                        pos_el = soup.new_tag("span")
                        pos_el["class"] = ["ldoce-phrv" if is_phrv else "ldoce-pos"]
                        for ch in list(n.contents):
                            pos_el.append(ch)
                        row.append(pos_el)
                        pos_done = True
                        continue
                if type(n) is NavigableString and not str(n).strip():
                    if extra.contents:
                        extra.append(n)
                    continue
                extra.append(n)
            if extra.contents and extra.get_text().strip():
                row.append(extra)
            new_children.append(row)
            idx += 1
            continue

        # 2) Numbered sense line: first <b> is "1. " / "2. " ...
        first_non_ws = next((n for n in nodes if _node_text(n).strip(" \t\r\n\xa0")), None)
        if getattr(first_non_ws, "name", None) == "b" and _LDOCE_SENSE_NUM_RE.match(first_non_ws.get_text()):
            close_sense()
            sense = soup.new_tag("section")
            sense["class"] = ["ldoce-sense"]
            num_col = soup.new_tag("div")
            num_col["class"] = ["ldoce-sense-num-col"]
            num_el = soup.new_tag("span")
            num_el["class"] = ["ldoce-sense-num"]
            num_el.string = first_non_ws.get_text().strip()
            num_col.append(num_el)
            sense.append(num_col)

            sense_body = soup.new_tag("div")
            sense_body["class"] = ["ldoce-sense-body"]
            sense_head = soup.new_tag("div")
            sense_head["class"] = ["ldoce-sense-head"]

            def_el = soup.new_tag("div")
            def_el["class"] = ["ldoce-def"]

            rest_nodes = nodes[nodes.index(first_non_ws) + 1:]
            has_title = False
            in_def = False

            def absorb_sense_node(n) -> None:
                nonlocal has_title, in_def
                _strip_node_inline_styles([n])
                name = getattr(n, "name", None)
                if not in_def and name == "b":
                    btxt = n.get_text().strip()
                    if not btxt:
                        return
                    if _CJK_RE.search(btxt):
                        cn_sp = soup.new_tag("span")
                        cn_sp["class"] = ["ldoce-signpost-cn"]
                        cn_sp["data-mdx-cn"] = "1"
                        cn_sp.string = btxt
                        sense_head.append(cn_sp)
                        has_title = True
                    elif btxt.isupper() or "mdx-c-cn" in (n.attrs.get("class") or []):
                        sp = soup.new_tag("span")
                        sp["class"] = ["ldoce-signpost"]
                        sp.string = btxt.lower()
                        sense_head.append(sp)
                        has_title = True
                    else:
                        ph = soup.new_tag("span")
                        ph["class"] = ["ldoce-sense-phrase"]
                        for ch in list(n.contents):
                            ph.append(ch)
                        sense_head.append(ph)
                        has_title = True
                    return
                if not in_def and name == "i":
                    itxt = n.get_text()
                    if _LDOCE_GRAM_RE.match(itxt):
                        gram = soup.new_tag("span")
                        gram["class"] = ["ldoce-gram"]
                        gram.string = _format_gram_text(itxt)
                        sense_head.append(gram)
                        return
                if not in_def and name == "font" and not ("mdx-c-accent" in (n.attrs.get("class") or [])):
                    # LDOCE wraps `[I,T] definition...` inside an unstyled <font> tag
                    for ch in list(n.contents):
                        absorb_sense_node(ch)
                    return
                if not in_def and type(n) is NavigableString:
                    cleaned_s = str(n).lstrip(" ,\t\r\n\xa0")
                    if not cleaned_s:
                        return
                    in_def = True
                    def_el.append(NavigableString(cleaned_s))
                    return
                in_def = True
                def_el.append(n)

            for rn in rest_nodes:
                absorb_sense_node(rn)

            if sense_head.contents:
                if not has_title:
                    sense_head["class"] = ["ldoce-sense-head", "is-inline"]
                    def_el["class"] = ["ldoce-def", "is-inline"]
                sense_body.append(sense_head)
            if def_el.contents:
                # Capitalize initial letter of standalone definition when signpost preceded it
                if has_title and type(def_el.contents[0]) is NavigableString:
                    s0 = str(def_el.contents[0])
                    if s0 and s0[0].islower():
                        def_el.contents[0].replace_with(NavigableString(s0[0].upper() + s0[1:]))
                sense_body.append(def_el)
            sense.append(sense_body)
            new_children.append(sense)
            current_sense = sense
            current_sense_body = sense_body
            idx += 1
            continue

        # 2b) Sub-sense line inside a sense: first <b> is "a." / "b." ...
        if (
            current_sense_body is not None
            and getattr(first_non_ws, "name", None) == "b"
            and _LDOCE_SUBSENSE_RE.match(first_non_ws.get_text())
        ):
            close_group()
            sub = soup.new_tag("div")
            sub["class"] = ["ldoce-subsense"]
            sub_num = soup.new_tag("span")
            sub_num["class"] = ["ldoce-subsense-num"]
            sub_num.string = first_non_ws.get_text().strip()
            sub.append(sub_num)

            sub_body = soup.new_tag("div")
            sub_body["class"] = ["ldoce-subsense-body"]
            in_sub_def = False

            def absorb_sub_node(n) -> None:
                nonlocal in_sub_def
                _strip_node_inline_styles([n])
                name = getattr(n, "name", None)
                if not in_sub_def and name == "i" and _LDOCE_GRAM_RE.match(n.get_text()):
                    gram = soup.new_tag("span")
                    gram["class"] = ["ldoce-gram"]
                    gram.string = _format_gram_text(n.get_text())
                    sub_body.append(gram)
                    sub_body.append(NavigableString(" "))
                    return
                if not in_sub_def and name == "font" and not ("mdx-c-accent" in (n.attrs.get("class") or [])):
                    for ch in list(n.contents):
                        absorb_sub_node(ch)
                    return
                if not in_sub_def and type(n) is NavigableString:
                    cleaned_s = str(n).lstrip(" ,\t\r\n\xa0")
                    if not cleaned_s:
                        return
                    in_sub_def = True
                    sub_body.append(NavigableString(cleaned_s))
                    return
                in_sub_def = True
                sub_body.append(n)

            for rn in nodes[nodes.index(first_non_ws) + 1:]:
                absorb_sub_node(rn)
            if sub_body.contents:
                sub.append(sub_body)
            append_block(sub)
            idx += 1
            continue

        # 2c) Key grammar cue line starting with ▪ (e.g. ▪ [+ down / up ...])
        if text.startswith("▪"):
            close_group()
            _strip_leading_prefix(nodes, "▪")
            cue = soup.new_tag("div")
            cue["class"] = ["ldoce-gram-cue"]
            mark = soup.new_tag("span")
            mark["class"] = ["ldoce-gram-cue-mark"]
            mark.string = "▪"
            cue.append(mark)
            for n in nodes:
                _strip_node_inline_styles([n])
                name = getattr(n, "name", None)
                if name in ("i", "font") and _LDOCE_GRAM_RE.match(_node_text(n)):
                    gram = soup.new_tag("span")
                    gram["class"] = ["ldoce-gram"]
                    gram.string = _format_gram_text(_node_text(n))
                    cue.append(gram)
                elif name == "font" and not ("mdx-c-accent" in (n.attrs.get("class") or [])):
                    for ch in list(n.contents):
                        _strip_node_inline_styles([ch])
                        cue.append(ch)
                else:
                    cue.append(n)
            append_block(cue)
            idx += 1
            continue

        # 3) Cross-reference / Synonym line: starts with --› or 【SYN】/【OPP】
        if text.startswith("--›") or text.startswith("【SYN】") or text.startswith("【OPP】"):
            close_group()
            xref = soup.new_tag("div")
            xref["class"] = ["ldoce-xref"]
            for n in nodes:
                _strip_node_inline_styles([n])
                if type(n) is NavigableString:
                    s = str(n)
                    if s.lstrip().startswith("--›"):
                        arrow = soup.new_tag("span")
                        arrow["class"] = ["ldoce-xref-arrow"]
                        arrow.string = "→"
                        xref.append(arrow)
                        rest = s.lstrip()[3:]
                        if rest:
                            xref.append(NavigableString(rest))
                        continue
                elif getattr(n, "name", None) == "span":
                    bm = _LDOCE_BOX_RE.match(n.get_text())
                    if bm:
                        tag = soup.new_tag("span")
                        tag["class"] = ["ldoce-xref-tag"]
                        tag.string = bm.group(1).strip()
                        xref.append(tag)
                        continue
                xref.append(n)
            append_block(xref)
            idx += 1
            continue

        # 4) Bullet line starting with •
        if text.startswith("•"):
            close_group()
            _strip_leading_prefix(nodes, "•")
            if _CJK_RE.search(text):
                cn_def = soup.new_tag("div")
                cn_def["class"] = ["ldoce-cn-def"]
                cn_def["data-mdx-cn"] = "1"
                cleaned_cn = _lines_text(nodes).replace(";", "；").rstrip("：:;； ")
                cn_def.string = cleaned_cn
                if cleaned_cn:
                    append_block(cn_def)
            else:
                ch_en = soup.new_tag("div")
                ch_en["class"] = ["ldoce-choice-en"]
                for n in nodes:
                    _strip_node_inline_styles([n])
                    ch_en.append(n)
                append_block(ch_en)
            idx += 1
            continue

        # 5) Pattern or Example line starting with »
        if text.startswith("»"):
            is_pattern = getattr(first_non_ws, "name", None) == "b"
            _strip_leading_prefix(nodes, "»")
            group_kind = "patterns" if is_pattern else "examples"
            if current_group is None or current_group[0] != group_kind:
                grp = soup.new_tag("div")
                grp["class"] = ["ldoce-patterns" if is_pattern else "ldoce-examples"]
                lbl = soup.new_tag("div")
                lbl["class"] = ["ldoce-group-label"]
                lbl.append(NavigableString("PATTERNS" if is_pattern else "EXAMPLES"))
                cn_lbl = soup.new_tag("span")
                cn_lbl["data-mdx-cn"] = "1"
                cn_lbl.string = " · 常见搭配" if is_pattern else " · 例句"
                lbl.append(cn_lbl)
                grp.append(lbl)
                list_el = soup.new_tag("div")
                list_el["class"] = ["ldoce-pattern-list" if is_pattern else "ldoce-example-list"]
                grp.append(list_el)
                append_block(grp)
                current_group = (group_kind, list_el, None)

            list_el = current_group[1]
            item = soup.new_tag("div")
            item["class"] = ["ldoce-pattern-item" if is_pattern else "ldoce-example-item"]
            en_el = soup.new_tag("div")
            en_el["class"] = ["ldoce-pattern-en" if is_pattern else "ldoce-example-en"]
            for n in nodes:
                _strip_node_inline_styles([n])
                if is_pattern and getattr(n, "name", None) == "i":
                    note_el = soup.new_tag("span")
                    note_el["class"] = ["ldoce-pattern-note"]
                    for ch in list(n.contents):
                        note_el.append(ch)
                    en_el.append(note_el)
                elif is_pattern and getattr(n, "name", None) == "b":
                    for ch in list(n.contents):
                        en_el.append(ch)
                elif not is_pattern and getattr(n, "name", None) == "font":
                    for ch in list(n.contents):
                        en_el.append(ch)
                else:
                    en_el.append(n)
            item.append(en_el)
            list_el.append(item)
            current_group = (group_kind, list_el, item)
            idx += 1
            continue

        # 6) Chinese translation following a pattern or example item
        if current_group is not None and current_group[2] is not None and _CJK_RE.search(text) and not text.startswith("※"):
            last_item = current_group[2]
            cn_cls = "ldoce-pattern-cn" if current_group[0] == "patterns" else "ldoce-example-cn"
            if last_item.find(class_=cn_cls) is None:
                cn_el = soup.new_tag("div")
                cn_el["class"] = [cn_cls]
                cn_el["data-mdx-cn"] = "1"
                cn_el.string = text
                last_item.append(cn_el)
                idx += 1
                continue

        # 7) Usage / warning note starting with ※
        if text.startswith("※"):
            close_group()
            _strip_leading_prefix(nodes, "※")
            note_el = soup.new_tag("div")
            note_el["class"] = ["ldoce-note"]
            mark_el = soup.new_tag("span")
            mark_el["class"] = ["ldoce-note-mark"]
            mark_el.string = "※"
            note_el.append(mark_el)
            for n in nodes:
                _strip_node_inline_styles([n])
                if type(n) is NavigableString and _CJK_RE.search(str(n)):
                    s = str(n)
                    m = re.search(r"[\u4e00-\u9fff]", s)
                    if m and m.start() > 0:
                        en_part = s[:m.start()]
                        cn_part = s[m.start():]
                        if en_part.strip():
                            note_el.append(NavigableString(en_part))
                        cn_sp = soup.new_tag("span")
                        cn_sp["data-mdx-cn"] = "1"
                        cn_sp.string = cn_part
                        note_el.append(cn_sp)
                        continue
                note_el.append(n)
            append_block(note_el)
            idx += 1
            continue

        # 8) Generic fallback line (also preserves primary headword if first line has no <hr>)
        close_group()
        line_el = soup.new_tag("div")
        line_el["class"] = ["ldoce-line"]
        for n in nodes:
            _strip_node_inline_styles([n])
            line_el.append(n)
        append_block(line_el)
        idx += 1

    soup.clear()
    for ch in new_children:
        soup.append(ch)


def _clone_bs_node(soup: BeautifulSoup, node):
    """Deep-clones a BeautifulSoup Tag or NavigableString within `soup`."""
    if type(node) is NavigableString:
        return NavigableString(str(node))
    if not hasattr(node, "name") or node.name is None:
        return NavigableString(str(node))
    cloned = soup.new_tag(node.name)
    for k, v in node.attrs.items():
        cloned.attrs[k] = list(v) if isinstance(v, list) else v
    for ch in node.contents:
        cloned.append(_clone_bs_node(soup, ch))
    return cloned


def _make_fold_details(soup: BeautifulSoup, kind: str, count: int, body_el):
    """Builds a closed native <details>/<summary> fold entry with bilingual label switching."""
    labels = {
        "examples": ("Examples", "例句", "ldoce-fold-examples"),
        "patterns": ("Patterns", "搭配", "ldoce-fold-patterns"),
        "xrefs": ("See also", "参见", "ldoce-fold-xrefs"),
    }
    en_lbl, cn_lbl, extra_cls = labels[kind]
    details = soup.new_tag("details")
    details["class"] = ["ldoce-fold", extra_cls]

    summary = soup.new_tag("summary")
    summary["class"] = ["ldoce-fold-summary"]
    title = soup.new_tag("span")
    title["class"] = ["ldoce-fold-title"]
    en_sp = soup.new_tag("span")
    en_sp["data-mdx-en"] = "1"
    en_sp.string = en_lbl
    cn_sp = soup.new_tag("span")
    cn_sp["data-mdx-cn"] = "1"
    cn_sp.string = cn_lbl
    title.append(en_sp)
    title.append(cn_sp)

    count_el = soup.new_tag("span")
    count_el["class"] = ["ldoce-fold-count"]
    count_el.string = f"({count})"

    summary.append(title)
    summary.append(count_el)
    details.append(summary)
    details.append(body_el)
    return details


def _fold_ldoce_groups(soup: BeautifulSoup) -> None:
    """Consolidates each sense's auxiliary examples, patterns, and cross-references into a
    compact horizontal bottom tray (.ldoce-sense-aux) of closed <details> folds, preserving
    pattern-to-example and subsense-to-example associations without merging across senses."""
    for sense_body in list(soup.find_all("div", class_="ldoce-sense-body")):
        example_blocks: list = []
        total_examples = 0
        pattern_items: list = []
        xref_items: list = []
        last_pattern_item = None
        active_subsense_label: str | None = None
        has_subsense = any(
            getattr(c, "name", None) and "ldoce-subsense" in (c.attrs.get("class") or [])
            for c in sense_body.contents
        )

        for ch in list(sense_body.contents):
            if not getattr(ch, "name", None):
                continue
            classes = set(ch.attrs.get("class") or [])

            if "ldoce-subsense" in classes:
                sub_num = ch.find(class_="ldoce-subsense-num")
                active_subsense_label = sub_num.get_text().strip() if sub_num else None
                last_pattern_item = None
                continue

            if "ldoce-patterns" in classes:
                p_list = ch.find("div", class_="ldoce-pattern-list", recursive=False)
                p_items = (p_list.find_all("div", class_="ldoce-pattern-item", recursive=False)
                           if p_list is not None
                           else ch.find_all("div", class_="ldoce-pattern-item"))
                extracted = [it.extract() for it in p_items]
                pattern_items.extend(extracted)
                last_pattern_item = extracted[0] if len(extracted) == 1 else None
                ch.decompose()
                continue

            if "ldoce-examples" in classes:
                ex_list = ch.find("div", class_="ldoce-example-list", recursive=False)
                ex_items = (ex_list.find_all("div", class_="ldoce-example-item", recursive=False)
                            if ex_list is not None
                            else ch.find_all("div", class_="ldoce-example-item"))
                extracted = [it.extract() for it in ex_items]
                if extracted:
                    total_examples += len(extracted)
                    if last_pattern_item is not None:
                        paired_wrap = soup.new_tag("div")
                        paired_wrap["class"] = ["ldoce-pattern-examples"]
                        for ex in extracted:
                            paired_wrap.append(_clone_bs_node(soup, ex))
                        last_pattern_item.append(paired_wrap)

                        pat_en = last_pattern_item.find(class_="ldoce-pattern-en")
                        ctx_text = pat_en.get_text(" ", strip=True) if pat_en is not None else ""
                        if ctx_text:
                            ex_grp = soup.new_tag("div")
                            ex_grp["class"] = ["ldoce-ex-group"]
                            ctx = soup.new_tag("div")
                            ctx["class"] = ["ldoce-ex-context"]
                            ctx.string = f"{active_subsense_label} {ctx_text}" if (active_subsense_label and has_subsense) else ctx_text
                            ex_grp.append(ctx)
                            for ex in extracted:
                                ex_grp.append(ex)
                            example_blocks.append(ex_grp)
                        else:
                            example_blocks.extend(extracted)
                    elif active_subsense_label and has_subsense:
                        ex_grp = soup.new_tag("div")
                        ex_grp["class"] = ["ldoce-ex-group"]
                        ctx = soup.new_tag("div")
                        ctx["class"] = ["ldoce-ex-context"]
                        ctx.string = active_subsense_label
                        ex_grp.append(ctx)
                        for ex in extracted:
                            ex_grp.append(ex)
                        example_blocks.append(ex_grp)
                    else:
                        example_blocks.extend(extracted)
                last_pattern_item = None
                ch.decompose()
                continue

            if "ldoce-xref" in classes:
                xref_items.append(ch.extract())
                last_pattern_item = None
                continue

            last_pattern_item = None

        aux = soup.new_tag("div")
        aux["class"] = ["ldoce-sense-aux"]
        if total_examples > 0:
            ex_list = soup.new_tag("div")
            ex_list["class"] = ["ldoce-example-list"]
            for block in example_blocks:
                ex_list.append(block)
            aux.append(_make_fold_details(soup, "examples", total_examples, ex_list))
        if pattern_items:
            pat_list = soup.new_tag("div")
            pat_list["class"] = ["ldoce-pattern-list"]
            for pat in pattern_items:
                pat_list.append(pat)
            aux.append(_make_fold_details(soup, "patterns", len(pattern_items), pat_list))
        if xref_items:
            xref_list = soup.new_tag("div")
            xref_list["class"] = ["ldoce-xref-list"]
            for xr in xref_items:
                xref_list.append(xr)
            aux.append(_make_fold_details(soup, "xrefs", len(xref_items), xref_list))
        if aux.contents:
            sense_body.append(aux)

    # Fold any standalone example or pattern blocks remaining outside numbered senses
    for grp in list(soup.find_all("div", class_="ldoce-examples")):
        ex_list = grp.find("div", class_="ldoce-example-list", recursive=False)
        items = (ex_list.find_all("div", class_="ldoce-example-item", recursive=False)
                 if ex_list is not None
                 else grp.find_all("div", class_="ldoce-example-item"))
        if not items:
            grp.decompose()
            continue
        if ex_list is None:
            ex_list = soup.new_tag("div")
            ex_list["class"] = ["ldoce-example-list"]
            for item in items:
                ex_list.append(item.extract())
        else:
            ex_list.extract()
        grp.replace_with(_make_fold_details(soup, "examples", len(items), ex_list))

    for grp in list(soup.find_all("div", class_="ldoce-patterns")):
        p_list = grp.find("div", class_="ldoce-pattern-list", recursive=False)
        items = (p_list.find_all("div", class_="ldoce-pattern-item", recursive=False)
                 if p_list is not None
                 else grp.find_all("div", class_="ldoce-pattern-item"))
        if not items:
            grp.decompose()
            continue
        if p_list is None:
            p_list = soup.new_tag("div")
            p_list["class"] = ["ldoce-pattern-list"]
            for item in items:
                p_list.append(item.extract())
        else:
            p_list.extract()
        grp.replace_with(_make_fold_details(soup, "patterns", len(items), p_list))


def _truncate_safely(soup: BeautifulSoup) -> str:
    """Remove trailing nodes or text until serialized HTML fits, preserving whole tags."""
    excess = len(str(soup)) - MAX_ENTRY_HTML
    stack = [(soup, False)]
    while excess > 0 and stack:
        node, visited = stack.pop()
        if node is soup:
            stack.extend((child, False) for child in node.contents)
            continue
        if isinstance(node, NavigableString):
            old_size = len(node.output_ready(formatter="minimal"))
            if old_size <= excess:
                node.extract()
                excess -= old_size
                continue
            # Escaped characters can expand (e.g. & becomes &amp;), so budget the
            # serialized string rather than the original text length.
            text = str(node)
            low, high = 0, len(text)
            while low < high:
                mid = (low + high + 1) // 2
                size = len(type(node)(text[:mid]).output_ready(formatter="minimal"))
                if size <= old_size - excess:
                    low = mid
                else:
                    high = mid - 1
            replacement = type(node)(text[:low])
            new_size = len(replacement.output_ready(formatter="minimal"))
            node.replace_with(replacement)
            excess -= old_size - new_size
            continue
        size = len(str(node))
        if visited or size <= excess or not node.contents:
            node.extract()
            excess -= size
        else:
            stack.append((node, True))
            stack.extend((child, False) for child in node.contents)
    result = str(soup)
    # Avoid ever returning a broken fragment if a special node serializes differently.
    return result if len(result) <= MAX_ENTRY_HTML else ""


# ------------------------------------------------------------------ on-demand MDX reading

_REDIRECT = re.compile(r"^@@@LINK=(.+?)\s*$")
MAX_REDIRECT_DEPTH = 5


class _LRUCache:
    """Small bounded LRU cache keyed by (fingerprint, word) -> raw record strings."""

    def __init__(self, max_entries: int, max_bytes: int):
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._data: OrderedDict[tuple, list[str]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key: tuple) -> list[str] | None:
        with self._lock:
            if key not in self._data:
                return None
            self._data.move_to_end(key)
            return self._data[key]

    def put(self, key: tuple, value: list[str]) -> None:
        size = sum(len(v.encode("utf-8")) for v in value)
        with self._lock:
            if key in self._data:
                self._bytes -= sum(len(v.encode("utf-8")) for v in self._data[key])
                del self._data[key]
            self._data[key] = value
            self._bytes += size
            while (len(self._data) > self._max_entries or self._bytes > self._max_bytes) and self._data:
                _, oldest = self._data.popitem(last=False)
                self._bytes -= sum(len(v.encode("utf-8")) for v in oldest)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._bytes = 0


def _read_utf16_record(mdx: MDX, offset: int, length: int) -> str:
    """Read only the matching blocks without byte-stripping UTF-16 before decoding.

    mdict-utils' get_record() strips raw bytes first, which can remove one half of a
    leading UTF-16 whitespace character and corrupt the alignment of the entire entry.
    Its own block decoder and record conversion avoid that loss.
    """
    pieces = []
    record_end = offset + length if length > 0 else None
    with open(mdx._fname, "rb") as source:  # noqa: SLF001 - mdict-utils record API
        source.seek(mdx._record_block_offset)  # noqa: SLF001
        if mdx._version >= 3:  # noqa: SLF001
            count = mdx._read_int32(source)  # noqa: SLF001
            mdx._read_number(source)  # noqa: SLF001
            index_position = None
            data_position = None
        else:
            count = mdx._read_number(source)  # noqa: SLF001
            entries = mdx._read_number(source)  # noqa: SLF001
            index_size = mdx._read_number(source)  # noqa: SLF001
            mdx._read_number(source)  # noqa: SLF001
            if entries != mdx._num_entries:  # noqa: SLF001
                raise ValueError("词典记录数量不匹配。")
            index_position = source.tell()
            data_position = index_position + index_size
        block_start = 0
        for _ in range(count):
            if mdx._version >= 3:  # noqa: SLF001
                block_size = mdx._read_int32(source)  # noqa: SLF001
                compressed_size = mdx._read_int32(source)  # noqa: SLF001
                data_position = source.tell()
            else:
                source.seek(index_position)
                compressed_size = mdx._read_number(source)  # noqa: SLF001
                block_size = mdx._read_number(source)  # noqa: SLF001
                index_position = source.tell()
            block_end = block_start + block_size
            if block_end > offset and (record_end is None or block_start < record_end):
                source.seek(data_position)
                block = mdx._decode_block(source.read(compressed_size), block_size)  # noqa: SLF001
                start = max(0, offset - block_start)
                end = block_size if record_end is None else min(block_size, record_end - block_start)
                pieces.append(block[start:end])
            data_position += compressed_size
            block_start = block_end
            if pieces and (record_end is None or block_start >= record_end):
                break
            if mdx._version >= 3:  # noqa: SLF001
                source.seek(data_position)
    if not pieces:
        raise ValueError("词典记录偏移超出范围。")
    return mdx._treat_record_data(b"".join(pieces)).decode("utf-8")  # noqa: SLF001


class _LoadedMdx:
    """One opened MDX file: keeps only a lightweight key index resident, decompresses
    individual records on demand. Lookups are O(1) via `exact_offsets`/`lower_keys` instead
    of scanning the whole key list, and `lookup_raw()` is safe to call from multiple threads
    concurrently (a single lock around load, fingerprint check/reload, and record read)."""

    def __init__(self, path: Path):
        self.path = path
        self._mdx: MDX | None = None
        # original key bytes -> every (offset, length) for that exact key (duplicates kept)
        self._exact_offsets: dict[bytes, list[tuple[int, int]]] | None = None
        # lowercase str -> every distinct original-case key bytes sharing that lowercase form
        self._lower_keys: dict[str, list[bytes]] | None = None
        self._loaded_fingerprint: tuple | None = None
        self._error: str | None = None
        self.status = "unloaded"  # unloaded | ready | missing | error
        self._lock = threading.Lock()
        self._cache = _LRUCache(_CACHE_MAX_ENTRIES, _CACHE_MAX_BYTES)

    def fingerprint(self) -> tuple:
        try:
            st = self.path.stat()
            return (str(self.path), st.st_size, st.st_mtime_ns)
        except OSError:
            return (str(self.path), -1, -1)

    def _unload_locked(self) -> None:
        self._mdx = None
        self._exact_offsets = None
        self._lower_keys = None
        self._loaded_fingerprint = None
        self._cache.clear()

    def _load_locked(self) -> None:
        if not self.path.is_file():
            self.status = "missing"
            self._error = "文件不存在"
            return
        try:
            mdx = MDX(str(self.path))
            key_list = mdx._key_list  # noqa: SLF001 - mdict-utils keeps no public accessor
            exact_offsets: dict[bytes, list[tuple[int, int]]] = {}
            lower_keys: dict[str, list[bytes]] = {}
            for i, (offset, key_bytes) in enumerate(key_list):
                length = key_list[i + 1][0] - offset if i + 1 < len(key_list) else -1
                exact_offsets.setdefault(key_bytes, []).append((offset, length))
                try:
                    key_text = key_bytes.decode("utf-8", "ignore")
                except AttributeError:
                    key_text = str(key_bytes)
                bucket = lower_keys.setdefault(key_text.lower(), [])
                if key_bytes not in bucket:
                    bucket.append(key_bytes)
            self._mdx = mdx
            self._exact_offsets = exact_offsets
            self._lower_keys = lower_keys
            self._loaded_fingerprint = self.fingerprint()
            self.status = "ready"
            self._error = None
        except Exception as error:  # noqa: BLE001 - isolate this dictionary's failure
            self._unload_locked()
            self.status = "error"
            self._error = str(error) or type(error).__name__

    def ensure_loaded(self) -> None:
        with self._lock:
            if self._mdx is not None:
                return
            self._load_locked()

    def retry_if_needed(self) -> None:
        """Allow a dictionary that previously failed/was missing to be retried (e.g. the
        file reappeared), without permanently locking the error in."""
        with self._lock:
            if self.status in ("missing", "error"):
                self._unload_locked()
                self.status = "unloaded"

    @property
    def error(self) -> str | None:
        return self._error

    def _records_for_offsets(self, key_bytes: bytes, offsets: list[tuple[int, int]]) -> list[str]:
        """Decompress only the record(s) at these offsets - never the whole file."""
        mdx = self._mdx
        out: list[str] = []
        errors = []
        for offset, length in offsets:
            if length == 0:
                continue  # Adjacent identical offsets represent an empty record.
            try:
                encoding = str(getattr(mdx, "_encoding", "")).upper().replace("_", "-")
                content = (_read_utf16_record(mdx, offset, length) if encoding.startswith("UTF-16")
                           else get_record(mdx, key_bytes, offset, length))
            except Exception as error:  # noqa: BLE001 - one bad record must not break other records
                errors.append(str(error) or type(error).__name__)
                continue
            text = content if isinstance(content, str) else content.decode("utf-8", "ignore")
            out.append(text.strip(" \t\r\n\x00"))
        if errors:
            self._unload_locked()
            self.status = "error"
            self._error = errors[0]
        return out

    def lookup_raw(self, word: str) -> list[str]:
        """Exact match on `word`; if nothing found, retries case-insensitively (every distinct
        original-case variant of the same lowercase form). Returns the raw (unsanitized,
        redirect-unresolved) record strings for every match. Thread-safe: a single lock
        guards loading, the on-disk-change fingerprint check/reload, and cache access."""
        with self._lock:
            if self._mdx is None:
                self._load_locked()
            elif self.fingerprint() != self._loaded_fingerprint:
                self._unload_locked()
                self._load_locked()
            if self._mdx is None or self._exact_offsets is None or self._lower_keys is None:
                return []

            cache_key = (self._loaded_fingerprint, word)
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

            key_bytes = word.encode("utf-8")
            offsets = self._exact_offsets.get(key_bytes)
            if offsets:
                records = self._records_for_offsets(key_bytes, offsets)
            else:
                records = []
                for variant in self._lower_keys.get(word.lower(), ()):
                    records.extend(self._records_for_offsets(variant, self._exact_offsets.get(variant, [])))
                    if self.status == "error":
                        break
            if self.status == "ready":
                self._cache.put(cache_key, records)
            return records


class MdxDictionary:
    """One user-registered MDX dictionary: id, display name, and its loaded file."""

    def __init__(self, dict_id: str, name: str, path: Path):
        self.id = dict_id
        self.name = name
        self.path = path
        self._loaded = _LoadedMdx(path)

    @property
    def status(self) -> str:
        return self._loaded.status

    @property
    def error(self) -> str | None:
        return self._loaded.error

    def fingerprint(self) -> tuple:
        return self._loaded.fingerprint()

    def retry_if_needed(self) -> None:
        self._loaded.retry_if_needed()

    def ensure_loaded(self) -> None:
        self._loaded.ensure_loaded()

    def lookup(self, word: str) -> list[MdxEntry]:
        """All non-redirect entries for `word` (multiple releases/senses kept, deduped by
        content hash). Redirects are resolved transparently with a bounded, cycle-safe walk."""
        results: list[MdxEntry] = []
        seen_hashes: set[str] = set()

        def resolve(key: str, depth: int, seen_keys: set[str]) -> None:
            norm_key = key.lower()
            if depth > MAX_REDIRECT_DEPTH or norm_key in seen_keys:
                return
            seen_keys.add(norm_key)
            for raw in self._loaded.lookup_raw(key):
                m = _REDIRECT.match(raw)
                if m:
                    resolve(m.group(1), depth + 1, seen_keys)
                    continue
                sanitized = sanitize_mdx_html(raw, force_ldoce=True) if self.id == FIXED_LDOCE_ID else sanitize_mdx_html(raw)
                digest = hashlib.sha256(sanitized.encode("utf-8", "ignore")).hexdigest()
                dedup_key = (norm_key, digest)
                if dedup_key in seen_hashes:
                    continue
                seen_hashes.add(dedup_key)
                results.append(MdxEntry(self.id, self.name, word, sanitized))

        resolve(word, 0, set())
        return results


class MdxDictionaryManager:
    """Holds the set of configured MDX dictionaries (enabled and disabled) and answers
    multi-dictionary lookups. Keeps a loaded MdxDictionary for every entry regardless of its
    enabled flag, so toggling or removing the file doesn't lose the loaded/cached state, and
    so status_report() can report a complete, accurate status for every saved registration."""

    def __init__(self):
        self._dicts: dict[str, MdxDictionary] = {}  # id -> dictionary, including disabled ones
        self._entries: list[dict] = []  # last configure() input, in order, for status_report()
        self._lock = threading.Lock()

    def reload(self) -> list[dict]:
        """Synchronize the live manager with the newest saved configuration."""
        with _config_lock:
            entries = load_config()
            self.configure(entries)
            return entries

    def configure(self, entries: list[dict]) -> None:
        """Replace the active dictionary set. Each entry: {id, name, path, enabled}. Reuses
        existing MdxDictionary instances (and their caches) when unchanged - including for
        disabled entries - so toggling one dictionary doesn't reset every other dictionary's
        loaded state, and re-enabling one doesn't force a reload."""
        with self._lock:
            existing_by_id = self._dicts
            loaded: dict[str, MdxDictionary] = {}
            for entry in entries[:MAX_DICTIONARIES]:
                try:
                    path = normalize_path(entry["path"])
                except (OSError, ValueError):
                    continue
                name = entry.get("name") or path.stem
                prior = existing_by_id.get(entry["id"])
                fingerprint = prior._loaded._loaded_fingerprint if prior else None
                if (prior is not None and prior.path == path and prior.name == name
                        and (fingerprint is None or fingerprint == prior._loaded.fingerprint())):
                    loaded[entry["id"]] = prior
                else:
                    loaded[entry["id"]] = MdxDictionary(entry["id"], name, path)
            self._dicts = loaded
            self._entries = list(entries[:MAX_DICTIONARIES])

    def has_enabled(self) -> bool:
        """Lightweight read-only check for whether at least one enabled dictionary exists on
        disk. Never opens, reads, or decompresses any MDX file."""
        with self._lock:
            entries = list(self._entries)
            dictionaries = dict(self._dicts)
        for entry in entries:
            if not entry.get("enabled", True):
                continue
            d = dictionaries.get(entry["id"])
            path = d.path if d is not None else Path(entry["path"])
            try:
                if path.is_file():
                    return True
            except OSError:
                continue
        return False

    def lookup(self, word: str, fallback: str | None = None) -> list[MdxEntry]:
        """Exact (+ case-insensitive fallback) lookup across every enabled dictionary.
        When `fallback` is given and differs from `word` (case-insensitively), dictionaries
        that miss `word` retry once with `fallback`. One dictionary's failure/exception
        never blocks the others."""
        results: list[MdxEntry] = []
        fb = (fallback or "").strip()
        if fb.lower() == word.strip().lower():
            fb = ""
        with self._lock:
            entries, dictionaries = self._entries, self._dicts
        for entry in entries:
            if not entry.get("enabled", True):
                continue
            d = dictionaries.get(entry["id"])
            if d is None:
                continue
            try:
                hits = d.lookup(word)
                if not hits and fb:
                    hits = d.lookup(fb)
                results.extend(hits)
            except Exception:  # noqa: BLE001 - isolate failures per dictionary
                continue
        return results

    def status_report(self) -> dict[str, dict]:
        """id -> {status, error, exists} for every saved dictionary registration, enabled or not:
        - disabled entry -> status "disabled"
        - file missing on disk -> status "missing", exists False
        - loaded successfully -> status "ready"
        - load failed -> status "error" with `error`
        - enabled but not yet queried -> status "unloaded"
        A file that reappears is reported as unloaded and retried on the next lookup."""
        out = {}
        with self._lock:
            entries, dictionaries = self._entries, self._dicts
        for entry in entries:
            d = dictionaries.get(entry["id"])
            exists = d.path.is_file() if d is not None else Path(entry["path"]).is_file()
            if not entry.get("enabled", True):
                out[entry["id"]] = {"status": "disabled", "error": None, "exists": exists}
                continue
            if not exists:
                out[entry["id"]] = {"status": "missing", "error": "文件不存在", "exists": False}
                continue
            if d is None:
                out[entry["id"]] = {"status": "unloaded", "error": None, "exists": exists}
                continue
            state = "unloaded" if d.status == "missing" else d.status
            out[entry["id"]] = {"status": state, "error": d.error if state == "error" else None, "exists": exists}
        return out
