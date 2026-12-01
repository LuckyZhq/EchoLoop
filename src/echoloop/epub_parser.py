"""Parse EPUB files without accessing the library, dictionary, or translation services."""
from __future__ import annotations

import logging
import math
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

log = logging.getLogger(__name__)
BLOCKS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "blockquote", "li", "div"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
IGNORED = {"script", "style"}
NON_BODY = re.compile(r"\b(?:cover|title[\s_-]*page|table[\s_-]*of[\s_-]*contents|contents|toc|nav|"
                      r"copyright|colophon|acknowledg(?:e)?ments)\b", re.I)
NON_BODY_TITLE = re.compile(r"^\s*(?:cover(?:\s+page)?|table\s+of\s+contents|contents|toc|目录)\s*[:.\-]*\s*$", re.I)
TOC_TITLE_RE = re.compile(r"^\s*(?:table\s+of\s+contents|contents|toc|目录)\s*[:.\-]*\s*$", re.I)
CHAPTER = re.compile(r"^(?:chapter|book|part|letter|prologue|epilogue)\b", re.I)
BODY_ONE_PAIR_RE = re.compile(
    r"^\s*(?:(?:chapter|ch\.?|part|book|act|section)\s+(?:1|i|one)\b|第\s*[一1]\s*[章回节部篇卷]|(?:1|i)(?:\s*$|\s*[.:：\-—–](?=\s|$)))",
    re.I,
)
BODY_TWO_PAIR_RE = re.compile(
    r"^\s*(?:(?:chapter|ch\.?|part|book|act|section)\s+(?:2|ii|two)\b|第\s*[二2]\s*[章回节部篇卷]|(?:2|ii)(?:\s*$|\s*[.:：\-—–](?=\s|$)))",
    re.I,
)
BODY_ONE_EXPLICIT_RE = re.compile(
    r"^\s*(?:(?:chapter|part|book|act|section)\s+(?:1|i|one)\b|第\s*[一1]\s*[章回节部])",
    re.I,
)
FRONTMATTER_TITLE_RE = re.compile(
    r"\b(?:praise\s+for|title\s*page|half[\s-]*title|copyright|colophon|imprint|dedication|epigraph|"
    r"preface|foreword|introduction|also\s+by|acknowledg(?:e)?ments)\b|"
    r"(?:前言|序言|致谢|版权|献词)",
    re.I,
)
FRONTMATTER_TEXT_RE = re.compile(
    r"\b(?:all\s+rights\s+reserved|copyright\s*©|copyright\s*\(c\)|isbn|published\s+by|"
    r"praise\s+for|dedicated\s+to)\b",
    re.I,
)
FRONTMATTER_FILE_RE = re.compile(
    r"(?:title[\s_-]*page|half[\s_-]*title|copyright|colophon|imprint|dedication|epigraph|"
    r"preface|foreword|acknowledg(?:e)?ments|praise)",
    re.I,
)
BACKMATTER_TITLE_RE = re.compile(
    r"\b(?:afterword|appendix|glossary|bibliography|index|about\s+the\s+author|"
    r"acknowledg(?:e)?ments|notes|colophon)\b|"
    r"(?:后记|附录|作者简介)",
    re.I,
)
BACKMATTER_FILE_RE = re.compile(
    r"(?:afterword|appendix|glossary|bibliography|about[\s_-]*(?:the[\s_-]*)?author|colophon)",
    re.I,
)
HIDDEN_FILE_RE = re.compile(r"^(?:cover|toc|nav|table[\s_-]*of[\s_-]*contents)(?:[-_]\d+)?$", re.I)
LANDMARK_FRONTMATTER = {
    "frontmatter", "titlepage", "halftitlepage", "copyright-page", "dedication",
    "epigraph", "preface", "foreword", "introduction", "acknowledgments", "acknowledgements",
}
LANDMARK_BACKMATTER = {"backmatter", "afterword", "appendix", "glossary", "bibliography", "index", "colophon"}
LANDMARK_HIDDEN = {"toc", "cover", "landmarks"}
WORDS = re.compile(r"\b[A-Za-z]+(?:['’][A-Za-z]+)*\b")
ABBREVIATION = re.compile(
    r"(?i)(?:\b(?:mr|mrs|ms|miss|dr|prof|st|sr|jr|rev|gen|col|capt|lt|hon|vs|etc|no|vol|ch)\."
    r"|\b(?:e\.g|i\.e|a\.m|p\.m)\.|(?:\b[a-z]\.){2,})$"
)
SENTENCE_END = re.compile(r"""(?:[.!?]+|…+)[\"”'’)\]]*""")
START = re.compile(r"\*{3}\s*START OF (?:THE |THIS )?PROJECT GUTENBERG", re.I)
END = re.compile(r"\*{3}\s*END OF (?:THE |THIS )?PROJECT GUTENBERG", re.I)


class EncryptedContentError(ValueError):
    """A spine document cannot be decoded as readable UTF-8 XHTML."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _path(base: str, href: str) -> tuple[str, str]:
    parts = urlsplit(href)
    if parts.scheme or parts.netloc:
        return "", ""
    path = posixpath.join(posixpath.dirname(base), unquote(parts.path)) if parts.path else base
    return posixpath.normpath(path), unquote(parts.fragment)


class _Node:
    def __init__(self, tag="", attrs=()):
        self.tag = tag.lower()
        self.attrs = dict(attrs)
        self.children = []


class _HTML(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = _Node()
        self.stack = [self.root]
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag.lower() not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                               "param", "source", "track", "wbr"}:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag.lower():
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _nodes(node):
    yield node
    for child in node.children:
        if isinstance(child, _Node):
            yield from _nodes(child)


def _text(node):
    if node.tag in IGNORED:
        return ""
    if node.tag == "br":
        return " "
    value = "".join(_text(child) if isinstance(child, _Node) else child for child in node.children)
    if node.tag == "sup" and re.fullmatch(r"\s*\[?\d+\]?\s*", value):
        return ""
    return value


def _clean(text):
    text = re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()
    if not text or re.fullmatch(r"\d+|[\s*_\-—–·•~]+", text):
        return ""
    return text


def _inspect_blocks(text):
    tree = _HTML(text).root
    body = next((node for node in _nodes(tree) if node.tag == "body"), tree)
    blocks, anchors, pending = [], {}, []

    doc_epub_types = set()
    for candidate in [body, *(child for child in body.children if isinstance(child, _Node) and child.tag == "section")]:
        for attr_key in ("epub:type", "role"):
            raw_val = (candidate.attrs.get(attr_key) or "").strip().lower()
            for token in raw_val.split():
                doc_epub_types.add(token[4:] if token.startswith("doc-") else token)

    link_count = 0
    link_text_len = 0

    def collect_links(node):
        nonlocal link_count, link_text_len
        if node.tag in IGNORED:
            return
        if node.tag == "a" and node.attrs.get("href"):
            label = _clean(_text(node))
            if label:
                link_count += 1
                link_text_len += len(label)
            return
        for child in node.children:
            if isinstance(child, _Node):
                collect_links(child)

    collect_links(body)
    total_text_len = len(_clean(_text(body)))
    is_toc_like = link_count >= 5 and total_text_len > 0 and (link_text_len / total_text_len) >= 0.60

    def visit(node):
        if node.tag in IGNORED:
            return
        identifier = node.attrs.get("id") or node.attrs.get("name")
        if identifier:
            pending.append(identifier)
        nested = any(child.tag in BLOCKS for child in _nodes(node) if child is not node)
        if node.tag in BLOCKS and not nested:
            value = _clean(_text(node))
            if value:
                for child in _nodes(node):
                    if child is not node:
                        identifier = child.attrs.get("id") or child.attrs.get("name")
                        if identifier:
                            pending.append(identifier)
                for identifier in pending:
                    anchors.setdefault(identifier, len(blocks))
                pending.clear()
                blocks.append({"text": value, "tag": node.tag})
            else:
                for child in _nodes(node):
                    if child is not node:
                        identifier = child.attrs.get("id") or child.attrs.get("name")
                        if identifier:
                            pending.append(identifier)
            return
        for child in node.children:
            if isinstance(child, _Node):
                visit(child)

    visit(body)
    return blocks, anchors, doc_epub_types, is_toc_like


def _blocks(text):
    blocks, anchors, _, _ = _inspect_blocks(text)
    return blocks, anchors


def split_sentences(text: str) -> list[str]:
    text = _clean(text)
    if not text:
        return []
    result, start = [], 0
    for match in SENTENCE_END.finditer(text):
        end = match.end()
        if end < len(text) and not text[end].isspace():
            continue
        fragment = text[start:end].strip()
        bare = re.sub(r"""[\"”'’)\]]+$""", "", fragment)
        if bare.endswith(".") and ABBREVIATION.search(bare):
            continue
        if (bare.endswith("...") or bare.endswith("…")) and text[end:].lstrip()[:1].islower():
            continue
        if fragment:
            result.append(fragment)
        start = end
    tail = text[start:].strip()
    if tail:
        result.append(tail)
    return result


def _read_xhtml(archive, path):
    try:
        raw = archive.read(path)
    except KeyError:
        log.warning("EPUB document missing: %s", path)
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise EncryptedContentError(f"EPUB content is not UTF-8: {path}") from error
    bad = sum(ord(char) < 32 and char not in "\n\r\t" for char in text)
    if "\x00" in text or (text and bad / len(text) > 0.02):
        raise EncryptedContentError(f"EPUB content is binary: {path}")
    return text


def _clean_page_label(label: str) -> str:
    text = re.sub(r"\s+", " ", str(label or "").replace("\xa0", " ")).strip()
    if not text or re.fullmatch(r"[\s*_\-—–·•~]+", text):
        return ""
    stripped = re.sub(r"^(?:page|p\.?)\s+", "", text, flags=re.I).strip()
    return stripped or text


def _nav_data(archive, manifest):
    """Extract TOC entries, EPUB 3 landmarks, and page-list targets from nav/NCX."""
    toc_entries = []
    landmarks: dict[str, set[str]] = {}
    page_list: list[tuple[str, str, str]] = []

    nav = next((item for item in manifest if "nav" in item["properties"].split()), None)
    if not nav:
        nav = next((item for item in manifest
                    if posixpath.basename(item["path"]).lower() in ("toc.xhtml", "nav.xhtml")), None)
    if nav:
        try:
            text = archive.read(nav["path"]).decode("utf-8-sig")
            tree = _HTML(text).root
            for element in _nodes(tree):
                if element.tag != "nav":
                    continue
                nav_types = {
                    (t[4:] if t.startswith("doc-") else t)
                    for t in ((element.attrs.get("epub:type") or element.attrs.get("role") or "").lower().split())
                }
                if "toc" in nav_types and not toc_entries:
                    for node in _nodes(element):
                        if node.tag == "a" and node.attrs.get("href"):
                            path, anchor = _path(nav["path"], node.attrs["href"])
                            title = _clean(_text(node))
                            if title and path:
                                toc_entries.append({"title": title, "href_path": path, "anchor_id": anchor})
                elif "landmarks" in nav_types:
                    for node in _nodes(element):
                        if node.tag == "a" and node.attrs.get("href"):
                            path, _ = _path(nav["path"], node.attrs["href"])
                            raw_t = (node.attrs.get("epub:type") or "").strip().lower()
                            if path and raw_t:
                                for tok in raw_t.split():
                                    landmarks.setdefault(path, set()).add(tok)
                elif "page-list" in nav_types or "pagelist" in nav_types:
                    for node in _nodes(element):
                        if node.tag == "a" and node.attrs.get("href"):
                            path, anchor = _path(nav["path"], node.attrs["href"])
                            label = _clean_page_label(_text(node))
                            if path and label:
                                page_list.append((path, anchor, label))
        except (KeyError, UnicodeError, ValueError) as error:
            log.warning("Cannot read EPUB navigation: %s", error)

    ncx = next((item for item in manifest if item["media"] == "application/x-dtbncx+xml"
                or item["path"].lower().endswith(".ncx")), None)
    if ncx:
        try:
            root = ElementTree.fromstring(archive.read(ncx["path"]))
            if not toc_entries:
                for point in root.iter():
                    if _local(point.tag) != "navpoint":
                        continue
                    label = next((child for child in point if _local(child.tag) == "navlabel"), None)
                    content = next((child for child in point if _local(child.tag) == "content"), None)
                    title = _clean("".join(label.itertext())) if label is not None else ""
                    if title and content is not None and content.get("src"):
                        path, anchor = _path(ncx["path"], content.get("src"))
                        if path:
                            toc_entries.append({"title": title, "href_path": path, "anchor_id": anchor})
            if not page_list:
                for target in root.iter():
                    if _local(target.tag) != "pagetarget":
                        continue
                    label_node = next((child for child in target if _local(child.tag) == "navlabel"), None)
                    content = next((child for child in target if _local(child.tag) == "content"), None)
                    label = _clean_page_label("".join(label_node.itertext())) if label_node is not None else ""
                    if label and content is not None and content.get("src"):
                        path, anchor = _path(ncx["path"], content.get("src"))
                        if path:
                            page_list.append((path, anchor, label))
        except (KeyError, ElementTree.ParseError, UnicodeError) as error:
            log.warning("Cannot read EPUB NCX: %s", error)

    return toc_entries, landmarks, page_list


def _toc(archive, manifest):
    entries, _, _ = _nav_data(archive, manifest)
    return [entry for entry in entries if not NON_BODY_TITLE.match(entry["title"])]


def _guide_landmarks(root, opf: str) -> dict[str, set[str]]:
    """Extract EPUB 2 <guide> reference types mapped to normalized href paths."""
    result: dict[str, set[str]] = {}
    guide = next((node for node in root.iter() if _local(node.tag) == "guide"), None)
    if guide is None:
        return result
    for node in guide:
        if _local(node.tag) != "reference":
            continue
        ref_type = (node.get("type") or "").strip().lower()
        href = node.get("href") or ""
        path, _ = _path(opf, href)
        if path and ref_type:
            normalized = "bodymatter" if ref_type == "text" else ref_type
            result.setdefault(path, set()).add(normalized)
    return result


def _cover(archive, manifest, cover_id):
    images = [item for item in manifest if item["path"].lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
    candidates = ([item for item in images if "cover-image" in item["properties"].split()] +
                  [item for item in images if item["id"] == cover_id] +
                  [item for item in images if "cover" in (item["id"] + item["path"]).lower()])
    for page in manifest:
        if posixpath.basename(page["path"]).lower() not in ("cover.xhtml", "cover.html"):
            continue
        try:
            tree = _HTML(archive.read(page["path"]).decode("utf-8-sig")).root
            image = next((node for node in _nodes(tree) if node.tag in ("img", "image")), None)
            if image:
                href = image.attrs.get("src") or image.attrs.get("href") or image.attrs.get("xlink:href")
                if href:
                    path, _ = _path(page["path"], href)
                    candidates.extend(item for item in images if item["path"] == path)
                    if path.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        candidates.append({"path": path})
        except (KeyError, UnicodeError, ValueError) as error:
            log.warning("Cannot read EPUB cover page: %s", error)
    for item in candidates:
        try:
            return {"data": archive.read(item["path"]), "extension": posixpath.splitext(item["path"])[1].lower()}
        except KeyError:
            log.warning("EPUB cover missing: %s", item["path"])
    return None


def _chapter(title, blocks):
    paragraphs = [block["text"] for block in blocks]
    normalized = lambda text: re.sub(r"\W+", "", text, flags=re.UNICODE).casefold()
    target = normalized(title)
    for index in reversed(range(min(2, len(paragraphs)))):
        value = normalized(paragraphs[index])
        if value and target and (
            value == target
            or (len(paragraphs[index]) < 80 and (target.startswith(value) or value.startswith(target)))
        ):
            paragraphs.pop(index)
    sentences = [{"p": index, "text": sentence} for index, paragraph in enumerate(paragraphs)
                 for sentence in split_sentences(paragraph)]
    return {"title": title, "paragraphs": paragraphs, "sentences": sentences,
            "word_count": sum(len(WORDS.findall(paragraph)) for paragraph in paragraphs)}


def _extract_isbn(candidates):
    """Return the first valid ISBN-10 or ISBN-13 found among (value, attrs) pairs."""
    for raw, attrs in candidates:
        scheme = next((v for k, v in attrs.items() if _local(k).lower() == "scheme"), "").lower()
        text = re.sub(r"^urn:isbn:", "", raw.strip(), flags=re.I)
        compact = re.sub(r"[\s-]+", "", text).upper()
        if re.fullmatch(r"97[89]\d{10}", compact) or re.fullmatch(r"\d{9}[\dX]", compact):
            return compact
        if "isbn" in scheme:
            digits = re.sub(r"[^0-9X]", "", compact)
            if len(digits) in (10, 13):
                return digits
    return ""


def _extract_metadata(metadata):
    """Extract standard Dublin Core and EPUB 2/3 metadata fields."""
    values = {}
    identifiers = []
    contributors = []
    refines_roles = {}
    if metadata is None:
        return values, "", []
    for node in metadata:
        name = _local(node.tag)
        if name == "meta" and node.get("refines") and node.get("property") == "role":
            ref_id = node.get("refines", "").lstrip("#")
            role = _clean("".join(node.itertext())).lower()
            if ref_id and role:
                refines_roles[ref_id] = role
            continue
        value = _clean("".join(node.itertext()))
        if not value:
            continue
        if name in ("title", "creator", "language", "description", "publisher", "date", "subject"):
            values.setdefault(name, []).append(value)
        elif name == "identifier":
            identifiers.append((value, dict(node.attrib)))
        elif name == "contributor":
            role = next((v for k, v in node.attrib.items() if _local(k).lower() == "role"), "").lower()
            contributors.append((node.get("id", ""), role, value))
    translators = []
    for cid, role, value in contributors:
        resolved = role or refines_roles.get(cid, "")
        if resolved in ("trl", "translator") and value not in translators:
            translators.append(value)
    return values, _extract_isbn(identifiers), translators


def _parse_pos_int(value: str) -> int | None:
    text = str(value or "").strip()
    return int(text) if re.fullmatch(r"[1-9]\d*", text) else None


def _norm_compare(text: str) -> str:
    return re.sub(r"\W+", "", str(text or ""), flags=re.UNICODE).casefold()


def _truncate_phrase(text: str, limit: int = 36) -> str:
    cleaned = _clean(text)
    if not cleaned:
        return ""
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit].rstrip()
    if " " in cut and len(cleaned) > limit and not cleaned[limit].isspace():
        head = cut.rsplit(" ", 1)[0].rstrip(" ,;:-")
        if head:
            cut = head
    return f"{cut}…"


def _infer_frontmatter_title(text: str, book_title: str, counter: int) -> str:
    low = text.lower()
    if re.search(r"\b(?:praise\s+for|acclaim\s+for)\b", low):
        return "Praise"
    if re.search(r"\b(?:copyright|all\s+rights\s+reserved|isbn|published\s+by)\b", low):
        return "Copyright"
    if re.search(r"\b(?:dedicated\s+to|for\s+my\b|dedication)\b", low):
        return "Dedication"
    norm_first = _norm_compare(text)
    norm_book = _norm_compare(book_title)
    if norm_first and norm_book and (norm_first == norm_book or norm_first.startswith(norm_book)):
        return "Title Page"
    short = _truncate_phrase(text, 36)
    return short or f"前言 {counter}"


def _infer_backmatter_title(text: str) -> str:
    low = text.lower()
    if "about the author" in low:
        return "About the Author"
    if "afterword" in low:
        return "Afterword"
    if "appendix" in low:
        return "Appendix"
    return _truncate_phrase(text, 36) or "附录"


def compute_chapter_pages(
    chapters: list[dict],
    *,
    body_start_page: int = 1,
    words_per_page: int = 250,
) -> list[dict]:
    """Compute pageStart, pageEnd, and pageSource for a list of chapter dicts."""
    start_page = max(1, int(body_start_page or 1))
    wpp = max(50, min(2000, int(words_per_page or 250)))
    result = [dict(ch) for ch in chapters]
    body_indices: list[int] = []

    def _write_page(ch: dict, p_start: str, p_end: str, source: str) -> None:
        ch["pageStart"] = p_start
        ch["pageEnd"] = p_end
        ch["pageSource"] = source
        if "page_start" in ch or "word_count" in ch:
            ch["page_start"] = p_start
            ch["page_end"] = p_end
            ch["page_source"] = source

    for idx, ch in enumerate(result):
        section = ch.get("section") or "body"
        custom_start = str(ch.get("customPageStart") or ch.get("custom_page_start") or "").strip()
        epub_start = str(ch.get("epubPageStart") or ch.get("epub_page_start") or "").strip()
        epub_end = str(ch.get("epubPageEnd") or ch.get("epub_page_end") or "").strip()
        if section == "body":
            body_indices.append(idx)
        elif custom_start:
            _write_page(ch, custom_start, "", "manual")
        elif epub_start:
            _write_page(ch, epub_start, epub_end, "epub")
        else:
            _write_page(ch, "", "", "")

    if not body_indices:
        return result

    anchors: list[tuple[int, int]] = []
    for b_pos, ch_idx in enumerate(body_indices):
        custom_start = str(result[ch_idx].get("customPageStart") or result[ch_idx].get("custom_page_start") or "").strip()
        parsed = _parse_pos_int(custom_start)
        if parsed is not None:
            anchors.append((b_pos, parsed))

    def _wc(b_pos: int) -> int:
        ch = result[body_indices[b_pos]]
        return max(0, int(ch.get("wordCount") if "wordCount" in ch else ch.get("word_count", 0) or 0))

    def _custom(b_pos: int) -> str:
        ch = result[body_indices[b_pos]]
        return str(ch.get("customPageStart") or ch.get("custom_page_start") or "").strip()

    def _epub(b_pos: int) -> tuple[str, str]:
        ch = result[body_indices[b_pos]]
        return (
            str(ch.get("epubPageStart") or ch.get("epub_page_start") or "").strip(),
            str(ch.get("epubPageEnd") or ch.get("epub_page_end") or "").strip(),
        )

    def _set_page(b_pos: int, p_start: str, p_end: str, source: str) -> None:
        _write_page(result[body_indices[b_pos]], p_start, p_end, source)

    # 1. Before first numeric anchor (or all body chapters if no numeric anchor)
    pre_limit = anchors[0][0] if anchors else len(body_indices)
    cursor = start_page
    for b_pos in range(pre_limit):
        custom = _custom(b_pos)
        epub_s, epub_e = _epub(b_pos)
        if custom:
            _set_page(b_pos, custom, "", "manual")
        elif epub_s:
            _set_page(b_pos, epub_s, epub_e, "epub")
            num_e = _parse_pos_int(epub_e) or _parse_pos_int(epub_s)
            if num_e is not None:
                cursor = max(cursor, num_e + 1)
        else:
            est_len = max(1, round(_wc(b_pos) / wpp))
            p_end = cursor + est_len - 1
            _set_page(b_pos, str(cursor), str(p_end), "estimated")
            cursor = p_end + 1

    if not anchors:
        return result

    # 2. Between consecutive numeric anchors [idx_a .. idx_b - 1]
    for a_i in range(len(anchors) - 1):
        idx_a, page_a = anchors[a_i]
        idx_b, page_b = anchors[a_i + 1]
        span = max(0, page_b - page_a)
        weights = [max(1, _wc(k)) for k in range(idx_a, idx_b)]
        total_w = sum(weights) or 1
        starts: dict[int, int] = {idx_a: page_a}
        prev_s = page_a
        cum_w = weights[0]
        for offset, k in enumerate(range(idx_a + 1, idx_b), 1):
            if not _custom(k):
                est_s = page_a + round(span * cum_w / total_w)
                est_s = max(prev_s, min(page_b, est_s))
                starts[k] = est_s
                prev_s = est_s
            cum_w += weights[offset]

        for k in range(idx_a, idx_b):
            custom = _custom(k)
            if k != idx_a and custom:
                _set_page(k, custom, "", "manual")
                continue
            s_val = starts[k]
            next_s = next((starts[m] for m in range(k + 1, idx_b) if m in starts), page_b)
            e_val = max(s_val, next_s - 1) if next_s > s_val else s_val
            _set_page(k, custom if k == idx_a else str(s_val), str(e_val), "manual" if k == idx_a else "estimated")

    # 3. From last numeric anchor to the end of body chapters
    last_idx, last_page = anchors[-1]
    cursor = last_page
    for b_pos in range(last_idx, len(body_indices)):
        custom = _custom(b_pos)
        if b_pos == last_idx:
            est_len = max(1, round(_wc(b_pos) / wpp))
            p_end = cursor + est_len - 1
            _set_page(b_pos, custom, str(p_end), "manual")
            cursor = p_end + 1
        elif custom:
            _set_page(b_pos, custom, "", "manual")
        else:
            est_len = max(1, round(_wc(b_pos) / wpp))
            p_end = cursor + est_len - 1
            _set_page(b_pos, str(cursor), str(p_end), "estimated")
            cursor = p_end + 1

    return result


def classify_and_paginate_chapters(
    chapters: list[dict],
    *,
    book_title: str = "",
    body_start_page: int = 1,
    words_per_page: int = 250,
) -> tuple[list[dict], int]:
    """Classify chapters into frontmatter/body/backmatter/hidden, name safely, and paginate."""
    n = len(chapters)
    if n == 0:
        return [], 1

    front_limit = max(6, math.ceil(n * 0.25))
    back_start = math.floor(n * 0.80)
    norm_book_title = _norm_compare(book_title)
    items = [dict(ch) for ch in chapters]

    for idx, ch in enumerate(items):
        raw_title = str(ch.get("raw_title") if "raw_title" in ch else ch.get("title") or "").strip()
        title_source = ch.get("title_source") or ch.get("titleSource") or ("toc" if raw_title else "fallback")
        etypes = {str(t).strip().lower() for t in (ch.get("epub_types") or ch.get("epubTypes") or []) if t}
        href_path = str(ch.get("href_path") or ch.get("hrefPath") or "")
        stem = posixpath.splitext(posixpath.basename(href_path))[0].lower() if href_path else ""
        is_toc_like = bool(ch.get("is_toc_like") if "is_toc_like" in ch else ch.get("isTocLike"))
        if TOC_TITLE_RE.match(raw_title):
            is_toc_like = True

        wc = int(ch.get("wordCount") if "wordCount" in ch else ch.get("word_count", 0) or 0)
        paras = ch.get("paragraphs")
        if isinstance(paras, list) and paras:
            head_text = " ".join(str(p) for p in paras[:3])
            first_para = str(paras[0])
        else:
            head_text = str(ch.get("preview") or "")
            first_para = head_text

        section = "body"
        if (
            etypes & LANDMARK_HIDDEN
            or is_toc_like
            or NON_BODY_TITLE.match(raw_title)
            or (title_source == "fallback" and stem and HIDDEN_FILE_RE.match(stem))
        ):
            section = "hidden"
        elif etypes & LANDMARK_FRONTMATTER:
            if "colophon" in etypes and idx >= back_start and n >= 4:
                section = "backmatter"
            else:
                section = "frontmatter"
        elif etypes & LANDMARK_BACKMATTER:
            if "colophon" in etypes and idx < front_limit:
                section = "frontmatter"
            else:
                section = "backmatter"
        elif idx < front_limit and "bodymatter" not in etypes:
            if (
                (norm_book_title and _norm_compare(raw_title) == norm_book_title and wc < 150)
                or (raw_title and FRONTMATTER_TITLE_RE.search(raw_title))
                or (title_source == "fallback" and stem and FRONTMATTER_FILE_RE.search(stem))
                or (wc < 260 and head_text and FRONTMATTER_TEXT_RE.search(head_text))
            ):
                section = "frontmatter"
        if section == "body" and n >= 2 and idx >= back_start and "bodymatter" not in etypes:
            if (
                (raw_title and BACKMATTER_TITLE_RE.search(raw_title))
                or (title_source == "fallback" and stem and BACKMATTER_FILE_RE.search(stem))
            ):
                section = "backmatter"

        ch["_raw_title"] = raw_title
        ch["_title_source"] = title_source
        ch["_etypes"] = etypes
        ch["_first_para"] = first_para
        ch["_head_text"] = head_text
        ch["is_toc_like"] = is_toc_like
        ch["section"] = section

    # Anchor body_start across non-hidden chapters
    non_hidden = [i for i, ch in enumerate(items) if ch["section"] != "hidden"]
    body_start = None
    if non_hidden:
        # Priority 1: landmarks bodymatter
        body_start = next((i for i in non_hidden if "bodymatter" in items[i]["_etypes"]), None)
        # Priority 2a: consecutive 1 -> 2 chapter sequence
        if body_start is None:
            for pos in range(len(non_hidden) - 1):
                i1, i2 = non_hidden[pos], non_hidden[pos + 1]
                t1, t2 = items[i1]["_raw_title"], items[i2]["_raw_title"]
                if t1 and t2 and BODY_ONE_PAIR_RE.match(t1) and BODY_TWO_PAIR_RE.match(t2):
                    body_start = i1
                    break
        # Priority 2b: explicit Chapter 1 / Part 1 / 第一章
        if body_start is None:
            body_start = next((i for i in non_hidden if items[i]["_raw_title"] and BODY_ONE_EXPLICIT_RE.match(items[i]["_raw_title"])), None)
        # Priority 3: first chapter preliminarily classified as body (or first non-hidden)
        if body_start is None:
            body_start = next((i for i in non_hidden if items[i]["section"] == "body"), non_hidden[0])

        for i in range(body_start):
            if items[i]["section"] != "hidden":
                items[i]["section"] = "frontmatter"
        items[body_start]["section"] = "body"

    fm_counter = 0
    body_counter = 0
    for ch in items:
        sec = ch["section"]
        raw_title = ch.pop("_raw_title", "")
        ch.pop("_title_source", None)
        etypes = ch.pop("_etypes", set())
        first_para = ch.pop("_first_para", "")
        head_text = ch.pop("_head_text", "")

        if sec == "frontmatter":
            ch["body_index"] = None
            ch["bodyIndex"] = None
            if not raw_title:
                fm_counter += 1
                ch["title"] = _infer_frontmatter_title(head_text or first_para, book_title, fm_counter)
            else:
                ch["title"] = raw_title
        elif sec == "body":
            body_counter += 1
            ch["body_index"] = body_counter
            ch["bodyIndex"] = body_counter
            ch["title"] = raw_title or f"Chapter {body_counter}"
        elif sec == "backmatter":
            ch["body_index"] = None
            ch["bodyIndex"] = None
            ch["title"] = raw_title or _infer_backmatter_title(head_text or first_para)
        else:  # hidden
            ch["body_index"] = None
            ch["bodyIndex"] = None
            if raw_title:
                ch["title"] = raw_title
            elif ch.get("is_toc_like"):
                ch["title"] = "Contents"
            elif "cover" in etypes:
                ch["title"] = "Cover"
            else:
                ch["title"] = _truncate_phrase(first_para, 36) or "隐藏页"

    paginated = compute_chapter_pages(items, body_start_page=body_start_page, words_per_page=words_per_page)
    first_body_idx = next((i + 1 for i, ch in enumerate(paginated) if ch["section"] == "body"), 1)
    return paginated, first_body_idx


def parse_epub(source):
    """Return metadata, cover bytes, and ordered chapter paragraphs and sentences."""
    filename = Path(source).stem if isinstance(source, (str, Path)) else "Untitled"
    with zipfile.ZipFile(source) as archive:
        container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
        rootfile = next((node.get("full-path") for node in container.iter()
                         if _local(node.tag) == "rootfile" and node.get("full-path")), None)
        if not rootfile:
            raise ValueError("EPUB container has no rootfile")
        opf = posixpath.normpath(unquote(rootfile))
        root = ElementTree.fromstring(archive.read(opf))
        metadata = next((node for node in root.iter() if _local(node.tag) == "metadata"), None)
        values, isbn, translators = _extract_metadata(metadata)
        cover_id = next((node.get("content") for node in (metadata if metadata is not None else [])
                         if _local(node.tag) == "meta" and node.get("name", "").lower() == "cover"), "")
        manifest_node = next((node for node in root.iter() if _local(node.tag) == "manifest"), None)
        manifest = []
        for node in (manifest_node if manifest_node is not None else []):
            if _local(node.tag) == "item" and node.get("href"):
                path, _ = _path(opf, node.get("href"))
                manifest.append({"id": node.get("id", ""), "path": path, "media": node.get("media-type", ""),
                                 "properties": node.get("properties", "")})
        by_id = {item["id"]: item for item in manifest}
        spine_node = next((node for node in root.iter() if _local(node.tag) == "spine"), None)
        spine = [by_id[node.get("idref")] for node in (spine_node if spine_node is not None else [])
                 if node.get("idref") in by_id and node.get("linear", "yes") != "no"]

        toc, nav_landmarks, page_list = _nav_data(archive, manifest)
        guide_landmarks = _guide_landmarks(root, opf)
        landmarks: dict[str, set[str]] = {}
        for path, types in guide_landmarks.items():
            landmarks.setdefault(path, set()).update(types)
        for path, types in nav_landmarks.items():
            landmarks.setdefault(path, set()).update(types)

        book_title = (values.get("title") or [filename])[0]
        if any(CHAPTER.match(entry["title"]) for entry in toc):
            toc = [entry for entry in toc if entry["title"].casefold() != book_title.casefold()]
        cover = _cover(archive, manifest, cover_id)
        files = [item for item in spine if (item["media"] in ("application/xhtml+xml", "text/html")
                 or item["path"].lower().endswith((".xhtml", ".html", ".htm")))
                 and "nav" not in item["properties"].split()]
        docs = []
        for item in files:
            text = _read_xhtml(archive, item["path"])
            if text is not None:
                try:
                    blocks, anchors, doc_etypes, is_toc_like = _inspect_blocks(text)
                    if blocks:
                        docs.append((item["path"], blocks, anchors, doc_etypes, is_toc_like))
                    else:
                        log.warning("Skipping empty EPUB document: %s", item["path"])
                except (ValueError, RecursionError) as error:
                    log.warning("Skipping malformed EPUB document %s: %s", item["path"], error)

        page_targets_by_path: dict[str, list[tuple[int, str]]] = {}
        doc_anchors = {path: anchors for path, _, anchors, _, _ in docs}
        for p_path, p_anchor, p_label in page_list:
            anchors_map = doc_anchors.get(p_path, {})
            b_idx = anchors_map.get(p_anchor, 0) if p_anchor else 0
            page_targets_by_path.setdefault(p_path, []).append((b_idx, p_label))

        all_blocks = [block for _, blocks, _, _, _ in docs for block in blocks]
        start = next((index for index, block in enumerate(all_blocks) if START.search(block["text"])), None)
        end = next((index for index, block in enumerate(all_blocks) if END.search(block["text"])), None)
        lower = start + 1 if start is not None else 0
        upper = end if end is not None else len(all_blocks)
        raw_chapters, offset = [], 0
        anchor_mode = any(len({entry["anchor_id"] for entry in toc if entry["href_path"] == path
                               and entry["anchor_id"]}) >= 2 for path, _, _, _, _ in docs)
        for path, blocks, anchors, doc_etypes, is_toc_like in docs:
            entries = [entry for entry in toc if entry["href_path"] == path]
            toc_title = next((entry["title"] for entry in entries), "")
            heading_title = next((block["text"] for block in blocks if block["tag"] in HEADINGS), "")
            first_toc_block = blocks[0]["text"] if blocks and TOC_TITLE_RE.match(blocks[0]["text"]) else ""
            is_toc_doc = bool(
                is_toc_like
                or (toc_title and TOC_TITLE_RE.match(toc_title))
                or (heading_title and TOC_TITLE_RE.match(heading_title))
                or first_toc_block
            )
            starts_by_index = {}
            if anchor_mode and not is_toc_doc:
                for entry in entries:
                    if entry["anchor_id"] in anchors:
                        starts_by_index.setdefault(anchors[entry["anchor_id"]], entry["title"])
            starts = sorted(starts_by_index.items())
            if is_toc_doc:
                single_title = toc_title or heading_title or first_toc_block
                single_source = "toc" if toc_title else ("heading" if heading_title else "fallback")
                spans = [(0, len(blocks), single_title, single_source)]
            elif starts:
                spans = [(index, starts[pos + 1][0] if pos + 1 < len(starts) else len(blocks), title, "toc")
                         for pos, (index, title) in enumerate(starts)]
            else:
                headings = [(index, block["text"]) for index, block in enumerate(blocks)
                            if (len(block["text"]) < 80 and CHAPTER.match(block["text"]))
                            or block["tag"] in ("h1", "h2")]
                chapter_heading_count = sum(1 for _, t in headings if CHAPTER.match(t))
                if len(docs) == 1 or chapter_heading_count >= 2:
                    spans = [(index, headings[pos + 1][0] if pos + 1 < len(headings) else len(blocks), title, "heading")
                             for pos, (index, title) in enumerate(headings)]
                    if not spans:
                        spans = [(0, len(blocks), toc_title, "toc" if toc_title else "fallback")]
                else:
                    if toc_title:
                        spans = [(0, len(blocks), toc_title, "toc")]
                    elif heading_title:
                        spans = [(0, len(blocks), heading_title, "heading")]
                    else:
                        spans = [(0, len(blocks), "", "fallback")]

            path_pages = page_targets_by_path.get(path, [])
            combined_etypes = sorted(set(doc_etypes) | set(landmarks.get(path, ())))
            for first, last, raw_title, title_source in spans:
                selected = [block for index, block in enumerate(blocks[first:last], first)
                            if lower <= offset + index < upper]
                chapter = _chapter(raw_title, selected)
                if chapter["sentences"]:
                    span_pages = [label for b_idx, label in path_pages if first <= b_idx < last]
                    chapter["href_path"] = path
                    chapter["raw_title"] = raw_title
                    chapter["title_source"] = title_source
                    chapter["is_toc_like"] = bool(is_toc_doc and len(spans) == 1)
                    chapter["epub_types"] = combined_etypes
                    chapter["epub_page_start"] = span_pages[0] if span_pages else ""
                    chapter["epub_page_end"] = span_pages[-1] if span_pages else ""
                    raw_chapters.append(chapter)
                else:
                    log.warning("Skipping empty EPUB chapter: %s", raw_title or path)
            offset += len(blocks)

        chapters, body_start_chapter = classify_and_paginate_chapters(raw_chapters, book_title=book_title)
        return {"title": book_title,
                "author": ", ".join(values.get("creator") or ["Unknown"]),
                "language": (values.get("language") or ["en"])[0].lower().replace("_", "-").split("-")[0],
                "description": (values.get("description") or [""])[0],
                "publisher": (values.get("publisher") or [""])[0],
                "edition_date": (values.get("date") or [""])[0],
                "isbn": isbn,
                "translator": ", ".join(translators),
                "subjects": values.get("subject") or [],
                "cover": cover,
                "chapters": chapters,
                "body_start_chapter": body_start_chapter,
                "total_chapters": len(chapters),
                "total_words": sum(chapter["word_count"] for chapter in chapters)}
