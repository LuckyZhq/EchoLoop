"""Unit tests for mdx_dictionary: sanitization, on-demand lookup, redirects, config atomicity.

Uses a fake MDX reader (monkeypatched at the module's MDX/get_record seams) instead of a
real binary .mdx file, since building one requires mdict-utils' writer and a real dictionary
is not needed to exercise the logic.
"""
from __future__ import annotations

import json

import pytest

from echoloop import mdx_dictionary as mdxmod


class _FakeMDX:
    """Stands in for mdict_utils.reader.MDX. `table` maps key -> list[html] (multi-entry)."""

    def __init__(self, path, table):
        self.path = path
        self._fname = str(path)
        self._table = {k: (v if isinstance(v, list) else [v]) for k, v in table.items()}
        offset = 0
        key_list = []
        self._contents = []
        for k, values in self._table.items():
            kb = k.encode("utf-8")
            for v in values:
                key_list.append((offset, kb))
                self._contents.append(v.encode("utf-8"))
                offset += 1
        self._key_list = key_list

    def keys(self):
        return [k.encode("utf-8") for k in self._table]


def _patch_mdx(monkeypatch, table_by_path):
    fakes: dict[str, _FakeMDX] = {}

    def fake_ctor(path):
        fake = _FakeMDX(path, table_by_path[str(path)])
        fakes[str(path)] = fake
        return fake

    def fake_get_record(md, key, offset, length):
        return md._contents[offset]

    monkeypatch.setattr(mdxmod, "MDX", fake_ctor)
    monkeypatch.setattr(mdxmod, "get_record", fake_get_record)
    return fakes


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    monkeypatch.setattr(mdxmod, "CONFIG_PATH", tmp_path / "mdx_dictionaries.json")


@pytest.fixture(autouse=True)
def _default_valid_mdx(monkeypatch):
    """add_dictionary() now opens the file with MDX() to validate it's readable. Tests that
    don't care about real dictionary content (most add/remove/toggle/config tests) get a
    stand-in that always succeeds; tests exercising real lookups override this via _patch_mdx."""
    class _AlwaysValidMDX:
        def __init__(self, path):
            self._fname = str(path)

        def keys(self):
            return []

    monkeypatch.setattr(mdxmod, "MDX", _AlwaysValidMDX)


# ------------------------------------------------------------------ core lookup

def test_exact_lookup(tmp_path, monkeypatch):
    dict_path = tmp_path / "a.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>hi</b>"}})

    d = mdxmod.MdxDictionary("id1", "A", dict_path)
    entries = d.lookup("hello")
    assert len(entries) == 1
    assert entries[0].html == "<b>hi</b>"
    assert entries[0].dictionary_id == "id1"
    assert entries[0].dictionary_name == "A"

    assert d.lookup("missing") == []


def test_case_insensitive_fallback(tmp_path, monkeypatch):
    dict_path = tmp_path / "a2.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"Monday": "<b>the first weekday</b>"}})

    d = mdxmod.MdxDictionary("id1b", "A2", dict_path)
    entries = d.lookup("monday")
    assert len(entries) == 1
    assert entries[0].html == "<b>the first weekday</b>"

    dict_path2 = tmp_path / "a3.mdx"
    dict_path2.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path2): {"English": "<b>cap E</b>", "english": "<b>lower e</b>"}})
    d2 = mdxmod.MdxDictionary("id1c", "A3", dict_path2)
    assert d2.lookup("English")[0].html == "<b>cap E</b>"
    assert d2.lookup("english")[0].html == "<b>lower e</b>"


def test_phrase_lookup_is_not_split(tmp_path, monkeypatch):
    dict_path = tmp_path / "phrase.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"pick it up": "<b>to lift something</b>"}})

    d = mdxmod.MdxDictionary("idp", "P", dict_path)
    entries = d.lookup("pick it up")
    assert len(entries) == 1
    assert entries[0].html == "<b>to lift something</b>"
    assert d.lookup("pick") == []


def test_concurrent_lookups_are_consistent(tmp_path, monkeypatch):
    import threading as _threading

    dict_path = tmp_path / "concurrent.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>hi</b>", "World": "<b>earth</b>"}})

    d = mdxmod.MdxDictionary("idc", "C", dict_path)
    errors = []

    def worker():
        try:
            for _ in range(20):
                assert d.lookup("hello")[0].html == "<b>hi</b>"
                assert d.lookup("world")[0].html == "<b>earth</b>"
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [_threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors


def test_reload_on_file_change(tmp_path, monkeypatch):
    dict_path = tmp_path / "changing.mdx"
    dict_path.write_text("", encoding="utf-8")
    fakes = _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>v1</b>"}})

    d = mdxmod.MdxDictionary("idv", "V", dict_path)
    assert d.lookup("hello")[0].html == "<b>v1</b>"

    import time

    time.sleep(0.01)
    dict_path.write_text("x", encoding="utf-8")  # changes size/mtime -> new fingerprint
    fakes_table = {str(dict_path): {"hello": "<b>v2</b>"}}
    _patch_mdx(monkeypatch, fakes_table)

    assert d.lookup("hello")[0].html == "<b>v2</b>"


def test_multiple_senses_are_all_kept(tmp_path, monkeypatch):
    dict_path = tmp_path / "multi.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"bank": ["<b>riverbank</b>", "<b>financial bank</b>"]}})

    d = mdxmod.MdxDictionary("idm", "M", dict_path)
    entries = d.lookup("bank")
    assert len(entries) == 2
    assert {e.html for e in entries} == {"<b>riverbank</b>", "<b>financial bank</b>"}


def test_dedup_by_content_hash_not_length(tmp_path, monkeypatch):
    dict_path = tmp_path / "dedup.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"x": ["<b>aaa</b>", "<b>bbb</b>", "<b>aaa</b>"]}})

    d = mdxmod.MdxDictionary("idd", "D", dict_path)
    entries = d.lookup("x")
    htmls = sorted(e.html for e in entries)
    assert htmls == ["<b>aaa</b>", "<b>bbb</b>"]


# ------------------------------------------------------------------ redirects

def test_redirect_follows_to_target(tmp_path, monkeypatch):
    dict_path = tmp_path / "b.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {
        str(dict_path): {
            "colour": "@@@LINK=color\n",
            "color": "<b>color entry</b>",
        }
    })

    d = mdxmod.MdxDictionary("id2", "B", dict_path)
    entries = d.lookup("colour")
    assert len(entries) == 1
    assert entries[0].html == "<b>color entry</b>"
    assert entries[0].key_text == "colour"


def test_redirect_with_trailing_null_bytes(tmp_path, monkeypatch):
    dict_path = tmp_path / "b2.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {
        str(dict_path): {
            "colour": "@@@LINK=color\n\x00\x00",
            "color": "<b>color entry</b>",
        }
    })
    d = mdxmod.MdxDictionary("id2b", "B2", dict_path)
    entries = d.lookup("colour")
    assert len(entries) == 1
    assert entries[0].html == "<b>color entry</b>"


def test_redirect_cycle_fails_safe(tmp_path, monkeypatch):
    dict_path = tmp_path / "c.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {
        str(dict_path): {
            "a": "@@@LINK=b\n",
            "b": "@@@LINK=a\n",
        }
    })

    d = mdxmod.MdxDictionary("id3", "C", dict_path)
    assert d.lookup("a") == []


def test_redirect_depth_exceeded_fails_safe(tmp_path, monkeypatch):
    dict_path = tmp_path / "d.mdx"
    dict_path.write_text("", encoding="utf-8")
    chain = {f"k{i}": f"@@@LINK=k{i + 1}\n" for i in range(10)}
    chain["k10"] = "<b>final</b>"
    _patch_mdx(monkeypatch, {str(dict_path): chain})

    d = mdxmod.MdxDictionary("id4", "D", dict_path)
    assert d.lookup("k0") == []


def test_partial_redirect_mixed_with_direct_entry(tmp_path, monkeypatch):
    dict_path = tmp_path / "mix.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"word": ["<b>direct sense</b>", "@@@LINK=other\n"], "other": "<b>other sense</b>"}})
    d = mdxmod.MdxDictionary("idmix", "Mix", dict_path)
    entries = d.lookup("word")
    htmls = sorted(e.html for e in entries)
    assert htmls == ["<b>direct sense</b>", "<b>other sense</b>"]


# ------------------------------------------------------------------ HTML sanitization

def test_sanitize_strips_script_and_event_handlers():
    raw = '<div onclick="alert(1)"><script>alert(1)</script><p>safe text</p></div>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "<script" not in cleaned
    assert "onclick" not in cleaned
    assert "safe text" in cleaned


def test_sanitize_strips_javascript_url():
    raw = '<a href="javascript:alert(1)">click</a>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "javascript:" not in cleaned
    assert "click" in cleaned


def test_sanitize_strips_remote_image():
    raw = '<img src="https://evil.example/a.png">'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "evil.example" not in cleaned


def test_sanitize_strips_remote_css_import_and_url():
    raw = '<style>@import url(https://evil.example/x.css); div { background: url(//evil.example/y.png); }</style>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "evil.example" not in cleaned
    assert "@import" not in cleaned


def test_sanitize_strips_sound_and_entry_protocol_but_keeps_text():
    raw = '<a href="sound://pron.mp3">speaker</a> <a href="entry://other">see also</a>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "sound://" not in cleaned
    assert "entry://" not in cleaned
    assert "speaker" in cleaned
    assert "see also" in cleaned


def test_sanitize_removes_dangerous_tags_entirely():
    raw = "<iframe src='https://x'></iframe><object></object><form><input></form><audio></audio><video></video>"
    cleaned = mdxmod.sanitize_mdx_html(raw)
    for tag in ("iframe", "object", "form", "input", "audio", "video"):
        assert f"<{tag}" not in cleaned


def test_sanitize_truncation_does_not_break_tags():
    big = "<p>" + ("x" * (mdxmod.MAX_ENTRY_HTML + 500)) + "</p>"
    cleaned = mdxmod.sanitize_mdx_html(big)
    assert len(cleaned) <= mdxmod.MAX_ENTRY_HTML + 10


def test_sanitize_empty_input():
    assert mdxmod.sanitize_mdx_html("") == ""
    assert mdxmod.sanitize_mdx_html(None) == ""


def test_sanitize_strips_tab_obfuscated_javascript_scheme():
    raw = '<a href="java\tscript:alert(1)">click</a>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "script:alert" not in cleaned
    assert "click" in cleaned


def test_sanitize_strips_svg_data_uri():
    raw = '<img src="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=">'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "svg+xml" not in cleaned


def test_sanitize_strips_local_relative_paths():
    raw = '<img src="a.png"><a href="b.html">link</a>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "a.png" not in cleaned
    assert "b.html" not in cleaned
    assert "link" in cleaned


def test_sanitize_keeps_safe_base64_image():
    raw = '<img src="data:image/png;base64,iVBORw0KGgo=">'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "data:image/png;base64" in cleaned


def test_sanitize_strips_import_inside_commented_style():
    raw = '<style>/* comment */ @import url(https://evil.example/x.css);</style>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "@import" not in cleaned
    assert "evil.example" not in cleaned


def test_sanitize_truncation_of_single_root_stays_closed_html():
    big = "<div><p>" + ("word &amp; " * 100000) + "</p></div>"
    cleaned = mdxmod.sanitize_mdx_html(big)
    assert len(cleaned) <= mdxmod.MAX_ENTRY_HTML
    assert cleaned.startswith("<div><p>word ")
    assert cleaned.endswith("</p></div>")
    assert not cleaned.endswith("&</p></div>")


def test_sanitize_removes_other_resource_attributes_and_css_escapes():
    raw = ('<img srcset="https://evil.example/x 1x" background="/x">'
           '<style>@/**/import url(https://evil.example/a);'
           'p{background:u\\72l(https://evil.example/b)}</style>')
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "evil.example" not in cleaned
    assert "srcset" not in cleaned and "background=" not in cleaned


def test_sanitize_truncation_discards_oversized_markup(monkeypatch):
    monkeypatch.setattr(mdxmod, "MAX_ENTRY_HTML", 40)
    cleaned = mdxmod.sanitize_mdx_html('<div title="' + 'x' * 100 + '">text</div>')
    assert len(cleaned) <= 40
    assert not cleaned or cleaned.endswith("</div>")


# ------------------------------------------------------------------ manager / isolation

def test_manager_isolates_single_dictionary_failure(tmp_path, monkeypatch):
    good_path = tmp_path / "good.mdx"
    good_path.write_text("", encoding="utf-8")
    bad_path = tmp_path / "bad.mdx"
    bad_path.write_text("", encoding="utf-8")

    def fake_ctor(path):
        if str(path) == str(bad_path):
            raise RuntimeError("corrupt mdx")
        return _FakeMDX(path, {"hello": "<b>good</b>"})

    monkeypatch.setattr(mdxmod, "MDX", fake_ctor)
    monkeypatch.setattr(mdxmod, "get_record", lambda md, key, offset, length: md._contents[offset])

    manager = mdxmod.MdxDictionaryManager()
    manager.configure([
        {"id": "good", "name": "Good", "path": str(good_path), "enabled": True},
        {"id": "bad", "name": "Bad", "path": str(bad_path), "enabled": True},
    ])

    results = manager.lookup("hello")
    assert len(results) == 1
    assert results[0].dictionary_id == "good"

    report = manager.status_report()
    assert report["bad"]["status"] == "error"
    assert report["good"]["status"] in ("ready", "unloaded")


def test_record_read_error_is_visible_and_retried(tmp_path, monkeypatch):
    dict_path = tmp_path / "read-error.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>ok</b>"}})
    real_get_record = mdxmod.get_record
    attempts = []

    def flaky(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise ValueError("damaged record")
        return real_get_record(*args)

    monkeypatch.setattr(mdxmod, "get_record", flaky)
    manager = mdxmod.MdxDictionaryManager()
    manager.configure([{"id": "e", "name": "Error", "path": str(dict_path), "enabled": True}])
    assert manager.lookup("hello") == []
    assert manager.status_report()["e"]["status"] == "error"
    assert manager.status_report()["e"]["error"] == "damaged record"
    assert manager.lookup("hello")[0].html == "<b>ok</b>"
    assert manager.status_report()["e"]["status"] == "ready"


def test_cache_byte_limit_counts_utf8():
    cache = mdxmod._LRUCache(max_entries=10, max_bytes=5)
    cache.put(("key",), ["你好"])
    assert cache.get(("key",)) is None


def test_manager_replaces_changed_file_on_configure(tmp_path, monkeypatch):
    path = tmp_path / "changed.mdx"
    path.write_text("old", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(path): {"hello": "<b>old</b>"}})
    entry = {"id": "same", "name": "Same", "path": str(path), "enabled": True}
    manager = mdxmod.MdxDictionaryManager()
    manager.configure([entry])
    assert manager.lookup("hello")
    previous = manager._dicts["same"]
    path.write_text("new file with different size", encoding="utf-8")
    manager.configure([entry])
    assert manager._dicts["same"] is not previous
    assert manager.status_report()["same"]["status"] == "unloaded"


def test_native_file_picker_runs_in_child_and_handles_cancel_or_error(monkeypatch):
    import sys
    from types import SimpleNamespace

    calls = []
    result = SimpleNamespace(returncode=0, stdout="")

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return result

    monkeypatch.setattr(mdxmod.subprocess, "run", run)
    assert mdxmod.choose_dictionary_file() == ""
    assert calls[0][0][:3] == [sys.executable, "-X", "utf8"]
    assert "root.destroy()" in calls[0][0][-1]
    result.stdout = "C:/词典.mdx"
    assert mdxmod.choose_dictionary_file() == "C:/词典.mdx"
    result.returncode = 1
    with pytest.raises(ValueError, match="无法打开文件选择窗口"):
        mdxmod.choose_dictionary_file()


@pytest.mark.parametrize("version", [2, 3])
def test_utf16_block_boundaries_keep_only_the_requested_record(tmp_path, version):
    import struct
    from types import SimpleNamespace

    blocks = ["甲".encode("utf-16-le"), "乙".encode("utf-16-le")]
    number = lambda value: struct.pack("<I", value)
    if version == 2:
        header = b"".join(map(number, (2, 1, 16, 4)))
        index = b"".join(number(len(block)) * 2 for block in blocks)
        contents = header + index + b"".join(blocks)
    else:
        header = number(2) + number(4)
        contents = header + b"".join(number(len(block)) * 2 + block for block in blocks)
    path = tmp_path / f"blocks-{version}.mdx"
    path.write_bytes(contents)
    read_number = lambda source: int.from_bytes(source.read(4), "little")
    fake = SimpleNamespace(
        _fname=str(path), _record_block_offset=0, _version=version, _num_entries=1,
        _read_number=read_number, _read_int32=read_number,
        _decode_block=lambda data, size: data,
        _treat_record_data=lambda data: data.decode("utf-16-le").encode("utf-8"),
    )
    assert mdxmod._read_utf16_record(fake, 0, -1) == "甲"
    assert mdxmod._read_utf16_record(fake, 0, 4) == "甲乙"


def test_zero_length_record_does_not_read_the_rest_of_the_block(tmp_path, monkeypatch):
    path = tmp_path / "empty-record.mdx"
    path.write_bytes(b"fixture")
    calls = []

    class SameOffsets:
        _key_list = [(0, b"hello"), (0, b"hello"), (6, b"next")]
        def __init__(self, filename): self._fname = filename

    monkeypatch.setattr(mdxmod, "MDX", SameOffsets)
    def record(_mdx, key, offset, length):
        calls.append((key, offset, length))
        return "<b>ok</b>"

    monkeypatch.setattr(mdxmod, "get_record", record)
    dictionary = mdxmod.MdxDictionary("id", "Test", path)
    assert [entry.html for entry in dictionary.lookup("hello")] == ["<b>ok</b>"]
    assert calls == [(b"hello", 0, 6)]


def test_manager_skips_missing_file(tmp_path):
    manager = mdxmod.MdxDictionaryManager()
    manager.configure([
        {"id": "x", "name": "X", "path": str(tmp_path / "nonexistent.mdx"), "enabled": True},
    ])
    assert manager.lookup("hello") == []


def test_manager_skips_disabled_entry(tmp_path, monkeypatch):
    dict_path = tmp_path / "e.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>hi</b>"}})

    manager = mdxmod.MdxDictionaryManager()
    manager.configure([
        {"id": "e", "name": "E", "path": str(dict_path), "enabled": False},
    ])
    assert manager.lookup("hello") == []


def test_manager_enforces_max_dictionaries(tmp_path, monkeypatch):
    paths = []
    table = {}
    for i in range(mdxmod.MAX_DICTIONARIES + 5):
        p = tmp_path / f"d{i}.mdx"
        p.write_text("", encoding="utf-8")
        paths.append(p)
        table[str(p)] = {"hello": f"<b>{i}</b>"}
    _patch_mdx(monkeypatch, table)

    manager = mdxmod.MdxDictionaryManager()
    entries = [{"id": str(i), "name": str(i), "path": str(p), "enabled": True} for i, p in enumerate(paths)]
    manager.configure(entries)
    assert len(manager._entries) == mdxmod.MAX_DICTIONARIES


def test_entry_html_truncated_to_max(tmp_path, monkeypatch):
    dict_path = tmp_path / "f.mdx"
    dict_path.write_text("", encoding="utf-8")
    huge = "<p>" + "x" * (mdxmod.MAX_ENTRY_HTML + 1000) + "</p>"
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": huge}})

    d = mdxmod.MdxDictionary("id5", "F", dict_path)
    entries = d.lookup("hello")
    assert len(entries) == 1
    assert len(entries[0].html) <= mdxmod.MAX_ENTRY_HTML + 10


def test_manager_reuses_instance_when_unchanged(tmp_path, monkeypatch):
    dict_path = tmp_path / "reuse.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>hi</b>"}})

    manager = mdxmod.MdxDictionaryManager()
    entries = [
        {"id": "r1", "name": "R1", "path": str(dict_path), "enabled": True},
        {"id": "r2", "name": "R2", "path": str(dict_path), "enabled": True},
    ]
    manager.configure(entries)
    first_instances = dict(manager._dicts)
    manager.configure(entries)
    second_instances = dict(manager._dicts)
    assert first_instances["r1"] is second_instances["r1"]
    assert first_instances["r2"] is second_instances["r2"]


# ------------------------------------------------------------------ config persistence / atomicity

def test_add_dictionary_persists_and_validates(tmp_path, monkeypatch):
    dict_path = tmp_path / "ok.mdx"
    dict_path.write_text("", encoding="utf-8")
    entries = mdxmod.add_dictionary(str(dict_path))
    assert len(entries) == 1
    assert entries[0]["path"] == str(dict_path.resolve())
    assert mdxmod.load_config() == entries


def test_add_dictionary_strips_quotes_and_whitespace(tmp_path):
    dict_path = tmp_path / "quoted.mdx"
    dict_path.write_text("", encoding="utf-8")
    entries = mdxmod.add_dictionary(f'  "{dict_path}"  ')
    assert entries[0]["path"] == str(dict_path.resolve())


def test_add_dictionary_rejects_duplicate_path_variants(tmp_path):
    dict_path = tmp_path / "dup.mdx"
    dict_path.write_text("", encoding="utf-8")
    mdxmod.add_dictionary(str(dict_path))
    with pytest.raises(ValueError):
        mdxmod.add_dictionary(f'"{dict_path}"')


def test_add_dictionary_rejects_missing_file(tmp_path):
    with pytest.raises(ValueError):
        mdxmod.add_dictionary(str(tmp_path / "nope.mdx"))


def test_add_dictionary_rejects_corrupt_file(tmp_path, monkeypatch):
    def fake_ctor(path):
        raise RuntimeError("bad magic header")

    monkeypatch.setattr(mdxmod, "MDX", fake_ctor)
    bad_path = tmp_path / "corrupt.mdx"
    bad_path.write_text("not a real mdx file", encoding="utf-8")
    with pytest.raises(ValueError, match="无法读取"):
        mdxmod.add_dictionary(str(bad_path))
    assert mdxmod.load_config() == []


def test_add_dictionary_enforces_max_dictionaries(tmp_path):
    for i in range(mdxmod.MAX_DICTIONARIES):
        p = tmp_path / f"d{i}.mdx"
        p.write_text("", encoding="utf-8")
        mdxmod.add_dictionary(str(p))
    extra = tmp_path / "overflow.mdx"
    extra.write_text("", encoding="utf-8")
    with pytest.raises(ValueError):
        mdxmod.add_dictionary(str(extra))


def test_remove_and_toggle_dictionary(tmp_path):
    dict_path = tmp_path / "rt.mdx"
    dict_path.write_text("", encoding="utf-8")
    entries = mdxmod.add_dictionary(str(dict_path))
    dict_id = entries[0]["id"]

    toggled = mdxmod.toggle_dictionary(dict_id, False)
    assert toggled[0]["enabled"] is False

    removed = mdxmod.remove_dictionary(dict_id)
    assert removed == []


def test_save_and_load_config_roundtrip(tmp_path, monkeypatch):
    config_path = tmp_path / "mdx_dictionaries.json"
    monkeypatch.setattr(mdxmod, "CONFIG_PATH", config_path)

    entries = [
        {"id": "a1", "name": "Alpha", "path": "D:/dicts/alpha.mdx", "enabled": True},
        {"id": "a2", "name": "Beta", "path": "D:/dicts/beta.mdx", "enabled": False},
    ]
    mdxmod.save_config(entries)
    loaded = mdxmod.load_config()
    assert loaded == entries


def test_load_config_missing_file_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(mdxmod, "CONFIG_PATH", tmp_path / "does_not_exist.json")
    assert mdxmod.load_config() == []


def test_load_config_corrupt_file_returns_empty(tmp_path, monkeypatch):
    config_path = tmp_path / "corrupt.json"
    config_path.write_text("not json{{{", encoding="utf-8")
    monkeypatch.setattr(mdxmod, "CONFIG_PATH", config_path)
    assert mdxmod.load_config() == []


def test_load_config_ignores_malformed_entries(tmp_path, monkeypatch):
    config_path = tmp_path / "partial.json"
    config_path.write_text(json.dumps([
        {"id": "ok", "path": "a.mdx", "name": "OK", "enabled": True},
        {"id": "no-path-key"},
        "not-a-dict",
        {"path": "no-id.mdx"},
    ]), encoding="utf-8")
    monkeypatch.setattr(mdxmod, "CONFIG_PATH", config_path)
    loaded = mdxmod.load_config()
    assert len(loaded) == 1
    assert loaded[0]["id"] == "ok"


# ------------------------------------------------------------------ status reporting

def test_status_report_reflects_disabled_missing_ready(tmp_path, monkeypatch):
    good_path = tmp_path / "g.mdx"
    good_path.write_text("", encoding="utf-8")
    missing_path = tmp_path / "missing.mdx"
    _patch_mdx(monkeypatch, {str(good_path): {"hello": "<b>hi</b>"}})

    manager = mdxmod.MdxDictionaryManager()
    manager.configure([
        {"id": "good", "name": "Good", "path": str(good_path), "enabled": True},
        {"id": "gone", "name": "Gone", "path": str(missing_path), "enabled": True},
        {"id": "off", "name": "Off", "path": str(good_path), "enabled": False},
    ])

    report = manager.status_report()
    assert report["good"]["status"] == "unloaded"
    assert report["good"]["exists"] is True
    assert report["gone"]["status"] == "missing"
    assert report["gone"]["exists"] is False
    assert report["off"]["status"] == "disabled"

    manager.lookup("hello")
    assert manager.status_report()["good"]["status"] == "ready"


def test_status_report_recovers_after_file_restored(tmp_path, monkeypatch):
    dict_path = tmp_path / "r.mdx"
    _patch_mdx(monkeypatch, {str(dict_path): {"hello": "<b>hi</b>"}})

    manager = mdxmod.MdxDictionaryManager()
    manager.configure([{"id": "r", "name": "R", "path": str(dict_path), "enabled": True}])
    assert manager.status_report()["r"]["status"] == "missing"

    dict_path.write_text("", encoding="utf-8")
    assert manager.lookup("hello")[0].html == "<b>hi</b>"
    assert manager.status_report()["r"]["status"] == "ready"


# ------------------------------------------------------------------ P0 polish & dual-mode & sanitization

def test_settings_html_mdx_status_is_readonly():
    from bs4 import BeautifulSoup

    html_path = mdxmod.Path(__file__).resolve().parents[1] / "src" / "echoloop" / "static" / "settings.html"
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    section = soup.find(id="mdxDictionaries")
    assert section is not None
    assert section.find(id="mdxDictList") is not None
    assert section.find(id="mdxDictStatus") is not None
    assert section.select_one("input, button, form") is None
    assert "朗文" in section.get_text()


def test_case_alternating_redirect_cycle_fails_safe(tmp_path, monkeypatch):
    dict_path = tmp_path / "cycle-case.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {
        str(dict_path): {
            "Word": "@@@LINK=word\n",
            "word": "@@@LINK=Word\n",
        }
    })
    d = mdxmod.MdxDictionary("id-cc", "CycleCase", dict_path)
    queried = []
    real_lookup_raw = d._loaded.lookup_raw

    def spy_lookup_raw(key):
        queried.append(key)
        return real_lookup_raw(key)

    monkeypatch.setattr(d._loaded, "lookup_raw", spy_lookup_raw)
    assert d.lookup("Word") == []
    assert queried == ["Word"]


def test_has_enabled_is_lightweight_and_respects_disk_state(tmp_path, monkeypatch):
    missing_path = tmp_path / "missing.mdx"
    present_path = tmp_path / "present.mdx"
    present_path.write_text("", encoding="utf-8")

    def fail_if_loaded(_path):
        raise AssertionError("has_enabled() must not open or read MDX files")

    monkeypatch.setattr(mdxmod, "MDX", fail_if_loaded)

    manager = mdxmod.MdxDictionaryManager()
    assert manager.has_enabled() is False

    manager.configure([{"id": "off", "name": "Off", "path": str(present_path), "enabled": False}])
    assert manager.has_enabled() is False

    manager.configure([{"id": "gone", "name": "Gone", "path": str(missing_path), "enabled": True}])
    assert manager.has_enabled() is False

    manager.configure([
        {"id": "off", "name": "Off", "path": str(present_path), "enabled": False},
        {"id": "ok", "name": "OK", "path": str(present_path), "enabled": True},
    ])
    assert manager.has_enabled() is True
    assert manager.status_report()["ok"]["status"] == "unloaded"


def test_api_lookup_dual_mode_and_fallback_key_text(tmp_path, monkeypatch):
    import threading
    from http.server import ThreadingHTTPServer
    from types import SimpleNamespace
    from urllib.request import urlopen

    from echoloop import server

    dict_path = tmp_path / "dual.mdx"
    dict_path.write_text("", encoding="utf-8")
    _patch_mdx(monkeypatch, {
        str(dict_path): {
            "offer": "<b>to propose</b>",
            "offering": "<b>a gift</b>",
        }
    })
    manager = mdxmod.MdxDictionaryManager()
    manager.configure([{"id": "d1", "name": "LDOCE", "path": str(dict_path), "enabled": True}])

    lookup_calls = []
    real_manager_lookup = manager.lookup

    def spy_lookup(word, fallback=None):
        lookup_calls.append((word, fallback))
        return real_manager_lookup(word, fallback=fallback)

    monkeypatch.setattr(manager, "lookup", spy_lookup)

    app = SimpleNamespace(dic=SimpleNamespace(lookup=lambda _: None), pipeline=None, mdx=manager)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}"

    def get_json(route):
        with urlopen(base + route, timeout=5) as resp:
            return json.load(resp)

    try:
        concise = get_json("/api/lookup?w=offering&mdx=0")
        assert concise["hasMdx"] is True
        assert concise["mdx"] == []
        assert lookup_calls == []

        surface_hit = get_json("/api/lookup?w=offering&mdx=1&fallback=offer")
        assert surface_hit["hasMdx"] is True
        assert len(surface_hit["mdx"]) == 1
        assert surface_hit["mdx"][0]["keyText"] == "offering"
        assert surface_hit["mdx"][0]["html"] == "<b>a gift</b>"

        fallback_hit = get_json("/api/lookup?w=offered&mdx=1&fallback=offer")
        assert fallback_hit["hasMdx"] is True
        assert len(fallback_hit["mdx"]) == 1
        assert fallback_hit["mdx"][0]["keyText"] == "offer"
        assert fallback_hit["mdx"][0]["html"] == "<b>to propose</b>"

        compat = get_json("/api/lookup?w=offer")
        assert compat["hasMdx"] is True
        assert compat["mdx"][0]["keyText"] == "offer"

        manager.configure([{"id": "d1", "name": "LDOCE", "path": str(dict_path), "enabled": False}])
        disabled = get_json("/api/lookup?w=offer&mdx=0")
        assert disabled["hasMdx"] is False
        assert disabled["mdx"] == []
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def test_sanitize_kingsoft_phonetic_pua_and_legacy_colors():
    from bs4 import BeautifulSoup

    raw = (
        '<font face="Kingsoft Phonetic Plain">5CfErIN ; 5RfErIN</font>'
        '<span style="font-family: Ksphonet, serif; color: green">5A B Q U V F W T \\ ^ 7i:</span>'
        '<p>\ue001\uf0b7word\ue002next</p>'
        '<p>◉verb offer◉noun</p>'
        '<font color="#0000ff">blue</font>'
        '<font color="red">red</font>'
        '<font color="#800000">maroon</font>'
        '<font color="#008000">中文</font>'
        '<font color="#ff6600">gram</font>'
        '<span style="color: #0000ff; font-weight: bold">styled</span>'
        '<hr color="blue">'
    )
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "ˈɒfərɪŋ ; ˈɔːfərɪŋ" in cleaned
    assert "ˈæ ɑː ʌ ʊ ʒ ʃ θ ð ɜ ɡ ˌiː" in cleaned
    assert not any(0xE000 <= ord(ch) <= 0xF8FF for ch in cleaned)
    assert "word next" in cleaned
    assert "· verb" in cleaned
    assert "offer · noun" in cleaned

    soup = BeautifulSoup(cleaned, "html.parser")
    fonts = soup.find_all("font")
    assert "mdx-ipa" in fonts[0].get("class", [])
    assert not fonts[0].has_attr("face")
    assert "mdx-c-accent" in fonts[1].get("class", [])
    assert not fonts[1].has_attr("color")
    assert "mdx-c-pos" in fonts[2].get("class", [])
    assert "mdx-c-pos" in fonts[3].get("class", [])
    assert "mdx-c-cn" in fonts[4].get("class", [])
    assert "mdx-c-gram" in fonts[5].get("class", [])

    spans = soup.find_all("span")
    assert "mdx-ipa" in spans[0].get("class", [])
    assert "mdx-c-phonetic" in spans[0].get("class", [])
    assert not spans[0].has_attr("style")
    assert "mdx-c-accent" in spans[1].get("class", [])
    assert "font-weight: bold" in spans[1].get("style", "")
    assert not soup.find("hr").has_attr("color")


def test_sanitize_ldoce_structuring_ksp_and_bilingual_markers():
    from bs4 import BeautifulSoup

    raw = (
        '<b style="color:blue;font-size:150%">remember</b><hr color=blue noshade>'
        '<FONT color=blue size=+1>re<font style="font-weight:lighter">∙</font>mem<font style="font-weight:lighter">∙</font>ber</font>'
        ' / <font face="Kingsoft Phonetic Plain, Tahoma" color=red>rI5mZmb[ </font><font color=black>;</font>'
        '<font face="Kingsoft Phonetic Plain, Tahoma" color=red> rI5membE</font> /'
        '<BR><font color=red>◙</font><b style="color:darkred">verb</b>'
        '<BR><b>1. </b><b style="color:darkgreen;text-transform:lowercase">THE PAST </b>'
        '<b style="color:#ff5000">过去</b>, <font><i style="color:darkgreen"> [I,T] </i> to have a picture</font>'
        '<BR><font color=#ff5000>• 记得;</font>'
        '<BR>--›<b> <a href="entry://forget">forget</a> </b>'
        '<BR><b style="color:#0044ff">&nbsp;»can / can\'t remember</b>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;记得/不记得</font>'
        '<BR><font color=#0044ff>&nbsp;»Do you <b>remember</b> Rosa?</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;你记得罗莎吗？</font>'
    )
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "◙" not in cleaned
    assert "rɪˈmɛmbɚ" in cleaned
    assert "rɪˈmembə" in cleaned

    soup = BeautifulSoup(cleaned, "html.parser")
    head = soup.find(class_="ldoce-head-primary")
    assert head is not None
    assert head["data-mdx-headword"] == "remember"
    assert "rɪˈmɛmbɚ" in head["data-mdx-phonetic"]
    assert soup.find(class_="ldoce-pos").get_text() == "verb"

    sense = soup.find(class_="ldoce-sense")
    assert sense is not None
    assert sense.find(class_="ldoce-sense-num-col").find(class_="ldoce-sense-num").get_text() == "1."
    sense_body = sense.find(class_="ldoce-sense-body")
    assert sense_body is not None
    assert sense_body.find(class_="ldoce-signpost").get_text() == "the past"
    assert sense_body.find(class_="ldoce-signpost-cn")["data-mdx-cn"] == "1"
    assert sense_body.find(class_="ldoce-gram").get_text() == "[I, T]"
    assert "To have a picture" in sense_body.find(class_="ldoce-def").get_text()
    assert sense_body.find(class_="ldoce-cn-def")["data-mdx-cn"] == "1"
    assert sense_body.find(class_="ldoce-cn-def").get_text() == "记得"

    aux = sense_body.find("div", class_="ldoce-sense-aux")
    assert aux is not None
    folds = aux.find_all("details", class_="ldoce-fold", recursive=False)
    assert len(folds) == 3
    assert [f.attrs["class"][1] for f in folds] == ["ldoce-fold-examples", "ldoce-fold-patterns", "ldoce-fold-xrefs"]
    assert all(not f.has_attr("open") for f in folds)

    ex_sum = folds[0].find("summary", class_="ldoce-fold-summary")
    assert ex_sum.find(attrs={"data-mdx-en": "1"}).get_text() == "Examples"
    assert ex_sum.find(attrs={"data-mdx-cn": "1"}).get_text() == "例句"
    assert ex_sum.find(class_="ldoce-fold-count").get_text() == "(1)"
    assert folds[0].find(class_="ldoce-ex-context").get_text() == "can / can't remember"
    assert folds[0].find(class_="ldoce-example-en").find("b").get_text() == "remember"
    assert folds[0].find(class_="ldoce-example-cn")["data-mdx-cn"] == "1"

    pat_sum = folds[1].find("summary", class_="ldoce-fold-summary")
    assert pat_sum.find(attrs={"data-mdx-en": "1"}).get_text() == "Patterns"
    assert pat_sum.find(attrs={"data-mdx-cn": "1"}).get_text() == "搭配"
    assert pat_sum.find(class_="ldoce-fold-count").get_text() == "(1)"
    assert folds[1].find(class_="ldoce-pattern-en").get_text() == "can / can't remember"
    assert folds[1].find(class_="ldoce-pattern-cn")["data-mdx-cn"] == "1"
    assert folds[1].find(class_="ldoce-pattern-examples").find(class_="ldoce-example-en") is not None

    xref_sum = folds[2].find("summary", class_="ldoce-fold-summary")
    assert xref_sum.find(attrs={"data-mdx-en": "1"}).get_text() == "See also"
    assert xref_sum.find(attrs={"data-mdx-cn": "1"}).get_text() == "参见"
    assert xref_sum.find(class_="ldoce-fold-count").get_text() == "(1)"
    assert not folds[2].find(class_="ldoce-xref").find("a").has_attr("href")


def test_ldoce_fold_multi_sense_pos_homograph_and_empty_guard():
    from bs4 import BeautifulSoup

    raw = (
        '<b style="color:blue;font-size:150%">fast</b><hr color=blue noshade>'
        '<font color=blue>fast¹</font> / <font face="Kingsoft Phonetic Plain">fAst</font> /'
        '<BR><font color=red>◙</font><b style="color:darkred">adj</b>'
        '<BR><b>1. </b><font>moving quickly</font>'
        '<BR><font color=#ff5000>• 快的;</font>'
        '<BR><font color=#0044ff>&nbsp;»a fast car</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;快车</font>'
        '<BR><font color=#0044ff>&nbsp;»How fast were you going?</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;你当时开得多快？</font>'
        '<BR><b>2. </b><b style="color:blue">hold fast</b>, <font>to hold tightly</font>'
        '<BR><font color=#ff5000>• 紧紧抓住;</font>'
        '<BR><font color=#0044ff>&nbsp;»Hold fast to the rope.</font>'
        '<BR><b style="color:red">※ </b>Use <b>quickly</b> for actions.'
        '<hr color=blue noshade>'
        '<font color=blue>fast²</font> / <font face="Kingsoft Phonetic Plain">fAst</font> /'
        '<BR><font color=red>◙</font><b style="color:darkred">verb</b>'
        '<BR><b>1. </b><font><i style="color:darkgreen">[I]</i> to eat no food</font>'
        '<BR><font color=#ff5000>• 斋戒;</font>'
        '<BR><b style="color:#0044ff">&nbsp;»fast for a day</b>'
        '<BR><font color=#0044ff>&nbsp;»They fasted until sunset.</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;他们斋戒到日落。</font>'
    )
    cleaned = mdxmod.sanitize_mdx_html(raw)
    soup = BeautifulSoup(cleaned, "html.parser")

    senses = soup.find_all("section", class_="ldoce-sense")
    assert len(senses) == 3
    assert all(s.find(class_="ldoce-sense-num-col") and s.find(class_="ldoce-sense-body") for s in senses)
    aux_list = soup.find_all("div", class_="ldoce-sense-aux")
    assert len(aux_list) == 3
    folds = soup.find_all("details", class_="ldoce-fold")
    assert len(folds) == 4
    assert [f.find("summary").find(class_="ldoce-fold-count").get_text() for f in folds] == ["(2)", "(1)", "(1)", "(1)"]
    assert all(not f.has_attr("open") for f in folds)

    # Core definitions, Chinese definitions, POS, and usage notes remain unfolded outside <details>
    assert all(d.find_parent("details") is None for d in soup.find_all(class_="ldoce-def"))
    assert all(d.find_parent("details") is None for d in soup.find_all(class_="ldoce-cn-def"))
    assert soup.find(class_="ldoce-note").find_parent("details") is None
    assert len(soup.find_all(class_="ldoce-pos-row")) == 2
    assert soup.find("hr", class_="ldoce-homograph-sep") is not None

    # Empty .ldoce-examples group is removed rather than rendering an empty <details>
    empty_soup = BeautifulSoup('<div class="ldoce-examples"><div class="ldoce-example-list"></div></div>', "html.parser")
    mdxmod._fold_ldoce_groups(empty_soup)
    assert empty_soup.find("details") is None


def test_ldoce_sense_layout_subsenses_gram_cues_and_pattern_pairing():
    from bs4 import BeautifulSoup

    raw = (
        '<b style="color:blue">run</b><hr color=blue noshade>'
        '<font color=blue>run</font> / <font face="Kingsoft Phonetic Plain">rQn</font> /'
        '<BR><font color=red>◙</font><b style="color:darkred">verb</b>'
        '<BR><b>1. </b><b style="color:darkgreen">MOVE</b> <b style="color:#ff5000">奔跑</b>'
        '<BR><b>a. </b><font><i>[I]</i> to move very quickly</font>'
        '<BR><font color=#ff5000>• 跑;</font>'
        '<BR><font color=blue>▪ [+ down / up]</font>'
        '<BR><font color=#0044ff>&nbsp;»Can you run as fast as Mike?</font>'
        '<BR><b>b. </b><font><i>[T]</i> to run a distance</font>'
        '<BR><b style="color:#0044ff">&nbsp;»run a mile</b>'
        '<BR><font color=#0044ff>&nbsp;»She ran a mile before breakfast.</font>'
        '<BR><b style="color:#0044ff">&nbsp;»run a marathon</b>'
        '<BR><font color=#0044ff>&nbsp;»He ran his first marathon last year.</font>'
        '<BR>--›<b> <a href="entry://jog">jog</a> </b>'
        '<BR>--›<b> <a href="entry://sprint">sprint</a> </b>'
        '<BR><b>2. </b><font><i>[I, T]</i> to organize or manage</font>'
        '<BR><b style="color:#0044ff">&nbsp;»run a business</b>'
        '<BR><b style="color:#0044ff">&nbsp;»run a school</b>'
        '<BR><font color=#0044ff>&nbsp;»She runs a small cafe.</font>'
    )
    cleaned = mdxmod.sanitize_mdx_html(raw)
    soup = BeautifulSoup(cleaned, "html.parser")
    senses = soup.find_all("section", class_="ldoce-sense")
    assert len(senses) == 2

    s1 = senses[0]
    assert len(s1.find_all(class_="ldoce-subsense")) == 2
    assert [n.get_text() for n in s1.find_all(class_="ldoce-subsense-num")] == ["a.", "b."]
    assert s1.find(class_="ldoce-gram-cue") is not None
    assert "[+ down / up]" in s1.find(class_="ldoce-gram-cue").get_text()
    assert all(el.find_parent("details") is None for el in s1.find_all(class_=["ldoce-subsense", "ldoce-gram-cue"]))

    s1_folds = s1.find(class_="ldoce-sense-aux").find_all("details", class_="ldoce-fold", recursive=False)
    assert [f.find(class_="ldoce-fold-count").get_text() for f in s1_folds] == ["(3)", "(2)", "(2)"]
    # Pattern -> example pairing preserved inside Patterns (2) and subsense context preserved in Examples (3)
    pat_items = s1_folds[1].find_all(class_="ldoce-pattern-item")
    assert len(pat_items) == 2
    assert "She ran a mile" in pat_items[0].find(class_="ldoce-pattern-examples").get_text()
    assert "He ran his first marathon" in pat_items[1].find(class_="ldoce-pattern-examples").get_text()
    ex_contexts = [c.get_text() for c in s1_folds[0].find_all(class_="ldoce-ex-context")]
    assert ex_contexts == ["a.", "b. run a mile", "b. run a marathon"]

    # Multi-item pattern list in sense 2 must NOT mis-attach general sense examples to the last pattern
    s2 = senses[1]
    s2_folds = s2.find(class_="ldoce-sense-aux").find_all("details", class_="ldoce-fold", recursive=False)
    assert [f.find(class_="ldoce-fold-count").get_text() for f in s2_folds] == ["(1)", "(2)"]
    assert s2_folds[1].find(class_="ldoce-pattern-examples") is None
    assert s2_folds[0].find(class_="ldoce-ex-context") is None


def test_non_ldoce_entry_keeps_original_layout_without_folding():
    raw = '<div class="entry"><p>1. A generic English definition.</p><p>Example: hello world.</p><script>evil()</script></div>'
    cleaned = mdxmod.sanitize_mdx_html(raw)
    assert "<details" not in cleaned
    assert "<script" not in cleaned
    assert "A generic English definition." in cleaned
