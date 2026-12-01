import json
import os
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlencode
from urllib.request import urlopen

import pytest

from echoloop import book_importer, config, reading, search, server, words


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LIBRARY_DIR", tmp_path / "library")
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    video_id = "video-one"
    article_id = "a000000000001"
    book_id = "b" + "1" * 32
    revision = "2" * 32
    classic_id = "a000000000002"
    words.save([
        {"en": "sustain", "zh": "维持", "note": "长期保持", "sentence": "Sustainable growth.",
         "status": "learning", "added": 20, "videoId": video_id, "time": 12.5},
        {"en": "clean code", "zh": "整洁代码", "status": "known", "added": 10},
    ])
    write_json(words.sentences_path(), [
        {"text": "We sustain growth.", "zh": "我们维持增长。", "title": "A saved quote",
         "articleId": article_id, "sentenceIndex": 7, "added": 30},
    ])
    write_json(config.LIBRARY_DIR / video_id / "data.json", {
        "id": video_id, "title": "Our sustainable future",
        "cues": [{"i": 3, "start": 12.5, "text": "We need sustainability.", "zh": "我们需要可持续发展。"}],
    })
    write_json(reading.article_path(article_id), {
        "id": article_id, "title": "Clean Code", "section": "periodical", "sourceName": "Example",
        "cues": [{"i": 7, "text": "Sustainable systems matter.", "zh": "可持续系统很重要。"}],
    })
    write_json(reading.article_path(classic_id), {
        "id": classic_id, "classicManaged": True, "bookId": book_id, "chapterIndex": 1,
    })
    write_json(book_importer.books_dir() / book_id / "manifest.json", {
        "id": book_id, "title": "Classic Book", "revision": revision,
        "chapters": [{"chapterIndex": 1, "articleId": classic_id}],
    })
    write_json(book_importer.chapter_path(book_id, revision, 1), {
        "id": classic_id, "title": "Chapter One", "section": "classic",
        "cues": [{"i": 4, "text": "A sustainable world.", "zh": "可持续的世界。"}],
    })
    search._cache.clear()
    yield {"video": video_id, "article": article_id, "classic": classic_id, "book": book_id,
           "revision": revision}
    search._cache.clear()


def test_all_sources_prefix_sorting_and_deep_links(library):
    result = search.search_all("SUSTAIN")
    assert result["counts"] == {"vocab": 1, "sentence": 1, "video": 2, "article": 2}
    assert result["total"] == 6
    assert result["results"][0]["title"] == "sustain"
    assert result["results"][0]["status"] == "learning"
    assert result["results"][0]["href"] == "/player/video-one?t=12.5"
    assert result["results"][1]["title"] == "Our sustainable future"
    assert {item["href"] for item in result["results"]} >= {
        "/player/video-one?t=12.5",
        "/reading/a000000000001#s7",
        "/reading/a000000000002#s4",
    }
    classic = next(item for item in result["results"] if item["href"].endswith("#s4"))
    assert classic["subtitle"] == "名著 · Classic Book"


def test_chinese_multiterm_and_vocab_fields(library):
    assert search.search_all("可持续", "article")["total"] == 2
    assert search.search_all("长期保持", "vocab")["results"][0]["title"] == "sustain"
    assert search.search_all("维持", "sentence")["results"][0]["text"] == "We sustain growth."
    result = search.search_all("CLEAN   CODE")
    assert result["results"][0]["type"] == "vocab"
    assert result["results"][0]["status"] == "known"
    assert any(item["type"] == "article" for item in result["results"])
    assert search.search_all("SUSTAIN growth", "sentence")["total"] == 1
    assert search.search_all("sustainable growth", "vocab")["total"] == 1


def test_new_custom_article_and_title_matches(library):
    article_id = "a000000000003"
    write_json(reading.article_path(article_id), {
        "id": article_id, "title": "Independent notes", "section": "custom",
        "cues": [{"i": 3, "text": "A custom passage.", "zh": "自定义段落。"}],
    })
    result = search.search_all("independent notes", "article")["results"][0]
    assert result["subtitle"] == "自定义文章"
    assert result["href"] == f"/reading/{article_id}#s3"
    assert search.search_all("自定义段落", "article")["total"] == 1
    assert search.search_all("saved quote", "sentence")["total"] == 1


def test_scope_limit_counts_and_missing_source(library):
    result = search.search_all("sustain", "article", 1)
    assert result["total"] == 2 and len(result["results"]) == 1
    assert result["counts"]["video"] == 2
    (config.LIBRARY_DIR / library["video"] / "data.json").unlink()
    assert search.search_all("sustain", "vocab")["results"][0]["href"] == "/vocab"
    assert search.search_all("sustain", "article", 0)["total"] == 2
    assert not search.search_all("sustain", "article", 0)["results"]


def test_snippet_keeps_match_and_context(library):
    path = config.LIBRARY_DIR / library["video"] / "data.json"
    write_json(path, {"title": "Example", "cues": [{
        "start": 12345.6789, "text": "Beginning " * 40 + "sustainability" + " ending" * 40,
        "zh": "开头" * 120 + "可持续发展" + "结尾" * 120,
    }]})
    english = search.search_all("sustain", "video")["results"][0]
    chinese = search.search_all("可持续发展", "video")["results"][0]
    assert english["text"].startswith("…") and "sustainability" in english["text"]
    assert english["text"].endswith("…") and len(english["text"]) <= 182
    assert english["href"].endswith("?t=12345.6789")
    assert "可持续发展" in chinese["zh"] and chinese["zh"].startswith("…")


def test_cache_reuses_updates_and_removes_files(library, monkeypatch):
    video_path = config.LIBRARY_DIR / library["video"] / "data.json"
    original = type(video_path).read_text
    reads = []

    def counted(path, *args, **kwargs):
        if path == video_path:
            reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(type(video_path), "read_text", counted)
    assert search.search_all("sustain", "video")["total"] == 2
    assert search.search_all("sustain", "video")["total"] == 2
    assert len(reads) == 1
    old_mtime = video_path.stat().st_mtime_ns
    write_json(video_path, {"title": "Changed", "cues": [{"start": 9, "text": "New phrase"}]})
    os.utime(video_path, ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))
    assert search.search_all("sustain", "video")["total"] == 0
    assert search.search_all("New phrase", "video")["results"][0]["href"] == "/player/video-one?t=9"
    assert len(reads) == 2
    video_path.unlink()
    assert search.search_all("New phrase", "video")["total"] == 0
    assert video_path not in search._cache


def test_classic_manifest_revision_switch(library):
    book_id = library["book"]
    new_revision = "3" * 32
    write_json(book_importer.chapter_path(book_id, new_revision, 1), {
        "id": library["classic"], "title": "Chapter One", "section": "classic",
        "cues": [{"i": 5, "text": "Replacement chapter"}],
    })
    assert search.search_all("sustainable", "article")["total"] == 2
    write_json(book_importer.books_dir() / book_id / "manifest.json", {
        "id": book_id, "title": "Classic Book", "revision": new_revision,
        "chapters": [{"chapterIndex": 1, "articleId": library["classic"]}],
    })
    assert search.search_all("sustainable", "article")["total"] == 1
    assert search.search_all("Replacement", "article")["results"][0]["href"].endswith("#s5")


def test_empty_search_does_not_load_sources(monkeypatch):
    def fail():
        raise AssertionError("empty search read the library")

    monkeypatch.setattr(words, "load", fail)
    assert search.search_all(" \t\n") == {
        "query": "", "total": 0, "counts": dict.fromkeys(search._TYPES, 0), "results": [],
    }
    assert search.search_all("!?")["total"] == 0


def test_http_search_endpoint(library):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}/api/search"
    try:
        with urlopen(base + "?" + urlencode({"q": "sustain", "scope": "video", "limit": 1})) as response:
            result = json.load(response)
        assert result["total"] == 2 and len(result["results"]) == 1
        with urlopen(base + "?q=++") as response:
            assert json.load(response)["total"] == 0
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
