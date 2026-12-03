"""Integration tests using actual MDX files generated in pytest's temporary directory."""
from __future__ import annotations

import json
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from echoloop import mdx_dictionary as mdx, server
from mdict_utils import writer


def write_mdx(path, entries, compression_type=2, encoding="utf8"):
    records = []
    handles = []
    try:
        for index, (key, html) in enumerate(entries):
            source = path.with_name(f"{path.stem}-{index}.record")
            data = html if isinstance(html, bytes) else html.encode("utf-16-le" if encoding == "utf16" else "utf-8")
            source.write_bytes(data)
            handles.append(str(source))
            records.append({"key": key, "path": str(source), "pos": 0, "size": len(data) + 1})
        builder = writer.MDictWriter(records, title="Test", description="pytest fixture",
                                    compression_type=compression_type, encoding=encoding,
                                    version="1.2" if compression_type == 1 else "2.0")
        with path.open("wb") as output:
            builder.write(output)
    finally:
        for source in handles:
            handle = writer.MDICT_OBJ.pop(source, None)
            if handle is not None:
                handle.close()


def test_real_registration_lookup_and_on_demand_reads(tmp_path, monkeypatch):
    path = tmp_path / "dictionary.mdx"
    write_mdx(path, [("hello", "<b>hi</b>"), ("Monday", "<i>weekday</i>"),
                     ("pick it up", "<p>lift</p>"), ("unused", "unused definition")])
    monkeypatch.setattr(mdx, "CONFIG_PATH", tmp_path / "config.json")
    registrations = mdx.add_dictionary(str(path), "Test dictionary")
    assert mdx.load_config() == registrations
    manager = mdx.MdxDictionaryManager()
    manager.configure(registrations)

    real_get_record = mdx.get_record
    calls = []

    def observe_record(*args):
        calls.append(args[1])
        return real_get_record(*args)

    monkeypatch.setattr(mdx, "get_record", observe_record)
    assert manager.lookup("hello")[0].html == "<b>hi</b>"
    assert calls == [b"hello"]
    assert manager.lookup("hello")[0].html == "<b>hi</b>"
    assert calls == [b"hello"]
    assert manager.lookup("monday")[0].html == "<i>weekday</i>"
    assert manager.lookup("pick it up")[0].html == "<p>lift</p>"
    assert manager.lookup("pick") == []
    assert b"unused" not in calls


def test_real_utf16_record_preserves_alignment_and_tolerates_bad_characters(tmp_path):
    path = tmp_path / "utf16.mdx"
    broken = "\r\n<b>hello".encode("utf-16-le") + b"\x00\xd8" + "世界</b>".encode("utf-16-le")
    write_mdx(path, [("hello", broken)], encoding="utf16")
    dictionary = mdx.MdxDictionary("utf16", "UTF-16", path)
    results = dictionary.lookup("hello")
    assert dictionary.status == "ready", dictionary.error
    assert [entry.html for entry in results] == ["<b>hello世界</b>"]


def test_real_lzo_dictionary_and_duplicate_keys(tmp_path, monkeypatch):
    from lzallright import LZOCompressor
    from mdict_utils.base import writemdict

    # The library writer expects python-lzo's five-byte header on compressed data.
    def compress(data):
        return b"\xf0" + struct.pack(">I", len(data)) + LZOCompressor().compress(data)

    monkeypatch.setattr(writemdict.lzo, "compress", compress, raising=False)
    path = tmp_path / "lzo.mdx"
    write_mdx(path, [("hello", "<b>one</b>"), ("hello", "<b>two</b>"),
                     ("hello", "<b>one</b>")], compression_type=1)
    dictionary = mdx.MdxDictionary("id", "LZO", path)
    results = dictionary.lookup("hello")
    assert dictionary.status == "ready", dictionary.error
    assert [entry.html for entry in results] == ["<b>one</b>", "<b>two</b>"]


def test_real_file_replacement_invalidates_cache(tmp_path):
    path = tmp_path / "dictionary.mdx"
    replacement = tmp_path / "replacement.mdx"
    write_mdx(path, [("hello", "<b>old</b>")])
    dictionary = mdx.MdxDictionary("id", "Test", path)
    assert dictionary.lookup("hello")[0].html == "<b>old</b>"
    write_mdx(replacement, [("hello", "<b>new definition</b>")])
    os.replace(replacement, path)
    assert dictionary.lookup("hello")[0].html == "<b>new definition</b>"


def test_real_corrupt_file_rejected_and_isolated(tmp_path, monkeypatch):
    path = tmp_path / "broken.mdx"
    path.write_bytes(b"not a valid MDX file")
    monkeypatch.setattr(mdx, "CONFIG_PATH", tmp_path / "config.json")
    with pytest.raises(ValueError, match="无法读取"):
        mdx.add_dictionary(str(path))
    assert mdx.load_config() == []
    dictionary = mdx.MdxDictionary("id", "Broken", path)
    assert dictionary.lookup("hello") == []
    assert dictionary.status == "error"


def test_fixed_dictionary_http_lifecycle(tmp_path, monkeypatch):
    from bs4 import BeautifulSoup

    legacy = tmp_path / "config.json"
    monkeypatch.setattr(mdx, "CONFIG_PATH", legacy)
    path = tmp_path / "fixed.mdx"
    monkeypatch.setattr(mdx, "FIXED_LDOCE_PATH", path)
    other = tmp_path / "other.mdx"
    write_mdx(other, [("foreign", "not the fixed dictionary")])
    mdx.save_config([{"id": "other", "name": "Other", "path": str(other), "enabled": True}])
    before = legacy.read_bytes()

    manager = mdx.MdxDictionaryManager()
    manager.configure(mdx.fixed_config())
    ecdict_queries = []
    app = SimpleNamespace(dic=SimpleNamespace(lookup=lambda word: ecdict_queries.append(word)),
                          pipeline=None, mdx=manager)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}"

    def request(route, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = Request(base + route, data=data, headers={"Content-Type": "application/json", "Origin": base})
        with urlopen(req, timeout=5) as response:
            return json.load(response)

    settings = "/api/settings/dictionaries"

    def status():
        entries = request(settings)["dictionaries"]
        assert len(entries) == 1
        entry = entries[0]
        assert entry["id"] == mdx.FIXED_LDOCE_ID
        assert entry["name"] == mdx.FIXED_LDOCE_NAME
        assert entry["path"] == str(path)
        assert entry["enabled"]
        return entry["status"]

    def verify_rejected(body):
        with pytest.raises(HTTPError) as error:
            request(settings, body)
        assert error.value.code == 405

    def assert_definition(query, expected, definition):
        result = request("/api/lookup?w=" + query)
        assert result["en"] == expected
        assert result["hasMdx"]
        entry = result["mdx"][0]
        assert entry["dictionaryId"] == mdx.FIXED_LDOCE_ID
        assert entry["dictionaryName"] == mdx.FIXED_LDOCE_NAME
        soup = BeautifulSoup(entry["html"], "html.parser")
        assert soup.select_one(".ldoce-line").get_text() == definition
        return entry

    try:
        assert status() == "missing"
        assert request("/api/lookup?w=hello")["hasMdx"] is False
        assert request("/api/lookup?w=foreign")["mdx"] == []
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(verify_rejected, [
                {"action": "choose"}, {"action": "add", "path": str(other)},
                {"action": "toggle", "id": mdx.FIXED_LDOCE_ID, "enabled": False},
                {"action": "remove", "id": mdx.FIXED_LDOCE_ID},
            ]))
        assert legacy.read_bytes() == before
        assert status() == "missing"

        path.write_bytes(b"invalid MDX")
        assert request("/api/lookup?w=hello")["mdx"] == []
        assert status() == "error"
        path.unlink()
        write_mdx(path, [("hello", "<b>hi</b>"), ("look up", "<b>search</b>"),
                         ("New York", "<b>city</b>"), ("zhcheck", '<span title="汉字">汉语</span>')])
        assert request("/api/lookup?w=hello&mdx=0")["mdx"] == []
        assert_definition("hello", "hello", "hi")
        assert_definition("look%20up", "look up", "search")
        assert_definition("New%20York", "New York", "city")
        assert "lookup" not in ecdict_queries and "newyork" not in ecdict_queries
        with monkeypatch.context() as localized:
            localized.setattr(server.i18n, "load", lambda *args: {
                "ui": "zh-CN", "native": "zh-TW", "zh": "zh-TW"})
            entry = assert_definition("zhcheck", "zhcheck", "汉语")
            assert 'title="汉字"' in entry["html"]
        assert status() == "ready"
        assert request("/api/lookup?w=foreign")["mdx"] == []
        path.unlink()
        assert status() == "missing"
        assert request("/api/lookup?w=hello")["mdx"] == []
        write_mdx(path, [("hello", "<b>restored</b>")])
        assert_definition("hello", "hello", "restored")
        assert status() == "ready"
        assert legacy.read_bytes() == before
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
