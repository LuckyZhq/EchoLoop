import io
import json
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from echoloop import annotate, book_importer, classics, config, periodicals, pipeline, reading, server, words
from test_epub_pipeline import make_epub, replace_epub

SCHEDULE_ENRICHMENT = reading.schedule_enrichment


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(annotate, "annotate_cues", lambda *args, **kwargs: None)
    monkeypatch.setattr(reading, "schedule_enrichment", lambda *args: None)
    app = SimpleNamespace(dic=object(), pipeline=pipeline.Pipeline(object()))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}", tmp_path
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def request(base, path, method="GET", data=None):
    try:
        with urlopen(Request(base + path, data=data, method=method), timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def upload(base, data, suffix=""):
    status, job = request(base, "/api/classics/import?filename=example.epub" + suffix, "POST", data)
    assert status == 200
    deadline = time.monotonic() + 10
    while job["stage"] not in ("done", "error") and time.monotonic() < deadline:
        time.sleep(0.01)
        _, job = request(base, "/api/jobs/" + job["id"])
    assert job["stage"] in ("done", "error")
    return job


def test_book_progress_round_trip(web, monkeypatch):
    base, _ = web
    prefetch = []
    monkeypatch.setattr(classics, "prefetch_next", lambda pipeline, book, chapter: prefetch.append((book, chapter)))
    book_id = upload(base, make_epub().getvalue())["videoId"]
    _, chapters = request(base, f"/api/classics/{book_id}/chapters")
    index = chapters[0]["chapterIndex"]
    status, raw = request(base, f"/api/reading/{chapters[0]['articleId']}")
    assert status == 200 and raw["content_status"] == "raw_ready"
    assert raw["source_type"] == "classic_chapter" and raw["sentences"]
    payload = json.dumps({"last_chapter_index": index, "last_sentence_index": 2,
                          "completed_chapter": index}).encode()
    status, progress = request(base, f"/api/classics/{book_id}/progress", "POST", payload)
    assert status == 200
    assert progress["last_chapter_index"] == index
    assert progress["last_sentence_index"] == 2
    assert progress["completed_chapters"] == [index]
    assert (book_id, index) in prefetch
    assert request(base, f"/api/classics/{book_id}/progress")[1] == progress
    assert request(base, f"/api/classics/{book_id}/progress", "POST",
                   b'{"last_chapter_index": -1}')[0] == 400


def test_manual_periodical_content_api(web, tmp_path, monkeypatch):
    base, _ = web
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "periodicals")
    monkeypatch.setattr(reading, "split_sentences", lambda text: [{"i": 0, "p": 0, "text": text}])
    aid = periodicals.article_id_for_url("https://example.com/manual")
    periodicals._save_index({aid: {
        "id": aid, "title": "Test", "source_name": "Example", "source_url": "https://example.com/manual",
        "category": "news", "content_cached": False,
    }})
    status, data = request(base, f"/api/periodicals/{aid}/manual_content", "POST",
                           b'{"content":"An English paragraph."}')
    assert status == 200 and data["content_status"] == "raw_ready"
    assert request(base, f"/api/reading/{aid}")[1]["sentences"][0]["text"] == "An English paragraph."
    assert request(base, f"/api/reading/{aid}/progress", "POST", b'{"completed":true}')[0] == 200
    assert request(base, f"/api/reading/{aid}")[1]["completedAt"]


def test_classic_api_returns_raw_then_background_enrichment(web, tmp_path, monkeypatch):
    from echoloop import settings

    base, _ = web
    source = tmp_path / "book.epub"
    source.write_bytes(make_epub().getvalue())
    book = book_importer.import_book(source, language="zh-CN", log=lambda _: None)["book"]
    aid = book["chapters"][0]["articleId"]
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(reading, "schedule_enrichment", SCHEDULE_ENRICHMENT)
    monkeypatch.setattr(settings, "load_settings", lambda: object())
    monkeypatch.setattr(settings, "settings_for_engine", lambda engine, current: engine)

    def enrich(text, dic, *, cues, settings, lang):
        entered.set()
        assert release.wait(5)
        for cue in cues:
            cue["zh"] = "译文"
        return {"cues": cues, "translator": "local"}

    monkeypatch.setattr(reading, "enrich_reading_unit", enrich)
    try:
        status, raw = request(base, f"/api/reading/{aid}")
        assert status == 200 and raw["content_status"] == "raw_ready"
        assert entered.wait(5)
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        _, updated = request(base, f"/api/reading/{aid}")
        if updated["content_status"] == "enriched":
            break
        time.sleep(0.01)
    assert updated["content_status"] == "enriched"
    assert all(sentence["zh"] == "译文" for sentence in updated["sentences"])


def test_web_upload_duplicate_overwrite_and_delete(web, monkeypatch):
    base, tmp_path = web
    monkeypatch.setattr(config, "LIBRARY_DIR", tmp_path / "library")
    assert request(base, "/api/classics/import", "POST", b"")[0] == 400
    assert request(base, "/api/classics/import", "POST", b"not a zip")[0] == 400
    oversized = Request(base + "/api/classics/import", data=b"", method="POST",
                        headers={"Content-Length": str(50 * 1024 * 1024 + 1)})
    with pytest.raises(HTTPError) as error:
        urlopen(oversized)
    assert error.value.code == 400
    data = make_epub().getvalue()
    first = upload(base, data)
    assert first["stage"] == "done" and not first["skipped"]
    book_id = first["videoId"]
    assert any(book["id"] == book_id for book in request(base, "/api/classics?summary=1")[1])
    assert upload(base, data)["skipped"]
    replaced = upload(base, data, "&overwrite=1")
    assert replaced["stage"] == "done" and not replaced["skipped"]
    assert list((book_importer.books_dir() / "_uploads").glob("*.epub")) == []
    assert request(base, "/api/classics/pride-and-prejudice", "DELETE")[0] == 404
    assert request(base, "/api/classics/b" + "0" * 32, "DELETE")[0] == 404
    assert request(base, "/api/classics/" + book_id, "DELETE") == (200, {"ok": True})
    assert all(book["id"] != book_id for book in request(base, "/api/classics?summary=1")[1])


def test_upload_error_cleans_temporary_file(web):
    base, _ = web
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("unrelated.txt", "invalid epub")
    assert upload(base, output.getvalue())["stage"] == "error"
    assert upload(base, make_epub(encrypted=True).getvalue())["stage"] == "error"
    assert list((book_importer.books_dir() / "_uploads").glob("*.epub")) == []


def test_missing_title_uses_safe_upload_filename(web):
    base, _ = web
    source = make_epub()
    with zipfile.ZipFile(source) as archive:
        opf = archive.read("OPS/pkg/content.opf").replace(b"<dc:title>Example</dc:title>", b"")
    data = replace_epub(make_epub(), {"OPS/pkg/content.opf": opf}).getvalue()
    status, job = request(base, "/api/classics/import?filename=..%2FMy%20Book.epub", "POST", data)
    assert status == 200
    deadline = time.monotonic() + 10
    while job["stage"] not in ("done", "error") and time.monotonic() < deadline:
        time.sleep(0.01)
        _, job = request(base, "/api/jobs/" + job["id"])
    assert job["stage"] == "done" and job["title"] == "My Book"


def test_import_reports_each_chapter(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    progress = []
    book_importer.import_book(source, dic=object(), annotator=lambda *args, **kwargs: None,
                              language="en", log=lambda _: None, progress=progress.append)
    assert progress == [0.5, 1.0]


def test_concurrent_uploads_import_only_once(web):
    base, _ = web
    data = make_epub().getvalue()
    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs = list(executor.map(lambda _: upload(base, data), range(2)))
    assert all(job["stage"] == "done" for job in jobs)
    assert sorted(job["skipped"] for job in jobs) == [False, True]
    assert jobs[0]["videoId"] == jobs[1]["videoId"]


def test_delete_shared_cover_and_preserve_collections(web, monkeypatch):
    base, tmp_path = web
    monkeypatch.setattr(config, "LIBRARY_DIR", tmp_path / "library")
    first = upload(base, make_epub().getvalue())["videoId"]
    second = upload(base, make_epub(ncx=True).getvalue())["videoId"]
    manifest = book_importer.load_manifest(first)
    second_manifest = book_importer.load_manifest(second)
    assert manifest["cover"] == second_manifest["cover"]
    cover = book_importer.covers_dir() / manifest["cover"].rsplit("/", 1)[-1]
    article_id = manifest["chapters"][0]["articleId"]
    words.add({"en": "opening", "articleId": article_id, "sentenceIndex": 0}, "article")
    words.add_sentence({"text": "First opening sentence.", "articleId": article_id, "sentenceIndex": 0})
    saved_words, saved_sentences = words.load(), words.load_sentences()
    assert not book_importer.delete_book("pride-and-prejudice")
    assert book_importer.delete_book(first)
    assert not (book_importer.books_dir() / first).exists()
    assert all(not reading.article_path(chapter["articleId"]).parent.exists() for chapter in manifest["chapters"])
    assert cover.exists()
    assert words.load() == saved_words and words.load_sentences() == saved_sentences
    assert book_importer.delete_book(second)
    assert not cover.exists()


def test_manifest_metadata_legacy_compat_and_classic_book_api(web, monkeypatch):
    from echoloop import book_catalog, classics
    base, _ = web
    monkeypatch.setattr(book_catalog, "schedule_book_enrichment", lambda book_id: False)

    job = upload(base, make_epub().getvalue())
    book_id = job["videoId"]
    manifest = book_importer.load_manifest(book_id)
    assert isinstance(manifest.get("metadata"), dict)
    assert manifest["metadata"]["status"] == "pending"

    # Legacy manifest without metadata key still works cleanly
    legacy = {k: v for k, v in manifest.items() if k != "metadata"}
    book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", legacy)
    status, books_list = request(base, "/api/classics?summary=1")
    assert status == 200
    assert any(b["id"] == book_id for b in books_list)
    info = classics.classic_book_info(book_id)
    assert info["title"] == manifest["title"]
    assert info["firstPublishedYear"] is None

    # Enrich manifest metadata manually and verify /api/reading/{id} attaches classicBook
    manifest["metadata"]["firstPublishedYear"] = 1813
    manifest["metadata"]["originalLanguage"] = "en"
    manifest["metadata"]["translator"] = "Sample Translator"
    book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", manifest)

    aid = manifest["chapters"][0]["articleId"]
    chapter = reading.load_article(aid)
    chapter["content_status"] = "enriched"
    reading.save_article(chapter)
    status, unit = request(base, f"/api/reading/{aid}")
    assert status == 200
    assert unit["classicBook"]["firstPublishedYear"] == 1813
    assert unit["classicBook"]["originalLanguage"] == "en"
    assert unit["classicBook"]["textLanguage"] == "en"
    assert unit["classicBook"]["translator"] == "Sample Translator"

    # Plain article must not include classicBook
    plain_id = reading.new_id()
    reading.save_article({
        "id": plain_id, "title": "Plain Note", "created": 1, "translator": "local",
        "lang": "en", "paragraphs": ["Hello world."], "section": "custom",
        "cues": [{"i": 0, "p": 0, "text": "Hello world.", "zh": "你好世界。"}],
    })
    status, plain_unit = request(base, f"/api/reading/{plain_id}")
    assert status == 200
    assert "classicBook" not in plain_unit


def test_metadata_services_health_endpoint(web, monkeypatch):
    from echoloop import book_catalog
    base, _ = web
    book_catalog._reset_state_for_tests()

    class _Resp:
        def __init__(self, text):
            self._data = text.encode("utf-8")
            self.status = 200
        def read(self):
            return self._data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=None):
        if "openlibrary.org" in req.full_url:
            return _Resp('{"docs":[{"key":"/works/OL1W","title":"the"}]}')
        if "googleapis.com" in req.full_url:
            return _Resp('{"items":[{"id":"1"}]}')
        return _Resp('{"results":[{"id":1}]}')

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    status, res = request(base, "/api/metadata-services/health")
    assert status == 200
    assert "checkedAt" in res
    assert len(res["services"]) == 3
    assert all(s["status"] in ("available", "slow") for s in res["services"])


def test_refresh_book_metadata_endpoint(web, monkeypatch):
    from echoloop import book_catalog
    base, _ = web
    book_catalog._reset_state_for_tests()
    monkeypatch.setattr(book_catalog, "schedule_book_enrichment", lambda book_id: False)

    status, _ = request(base, "/api/classics/nonexistent-book/metadata/refresh", "POST", b"{}")
    assert status == 404

    job = upload(base, make_epub().getvalue())
    book_id = job["videoId"]
    manifest = book_importer.load_manifest(book_id)
    manifest["metadata"]["status"] = "checked"
    manifest["metadata"]["checkedAt"] = "2026-11-27T00:00:00+00:00"
    manifest["metadata"]["publisher"] = "EPUB Original"
    manifest["metadata"]["fieldSources"]["publisher"] = "epub"
    book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", manifest)
    book_catalog._book_cooldowns[book_id] = 9999999999.0

    class _Resp:
        def __init__(self, text):
            self._data = text.encode("utf-8")
            self.status = 200
        def read(self):
            return self._data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=None):
        if "openlibrary.org/search.json" in req.full_url:
            return _Resp(json.dumps({
                "docs": [{
                    "key": "/works/OL22W",
                    "title": manifest["title"],
                    "author_name": [manifest["author"]],
                    "first_publish_year": 1813,
                    "publisher": ["External Publisher"],
                }]
            }))
        if "openlibrary.org/works/OL22W.json" in req.full_url:
            return _Resp(json.dumps({"original_languages": [{"key": "/languages/eng"}]}))
        return _Resp(json.dumps({"items": [], "results": []}))

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    status, res = request(base, f"/api/classics/{book_id}/metadata/refresh", "POST", b"{}")
    assert status == 200
    assert res["status"] == "enriched"
    assert "firstPublishedYear" in res["updatedFields"]
    assert res["metadata"]["firstPublishedYear"] == 1813
    assert res["metadata"]["publisher"] == "EPUB Original"


def test_metadata_search_and_apply_endpoints(web, monkeypatch):
    from echoloop import book_catalog
    base, _ = web
    monkeypatch.setattr(book_catalog, "schedule_book_enrichment", lambda book_id: False)

    job = upload(base, make_epub().getvalue())
    book_id = job["videoId"]

    class _Resp:
        def __init__(self, text):
            self._data = text.encode("utf-8")
            self.status = 200
        def read(self):
            return self._data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=None):
        if "openlibrary.org/search.json" in req.full_url:
            return _Resp(json.dumps({
                "docs": [
                    {"key": "/works/OL30W", "title": "Emma", "author_name": ["Jane Austen"], "first_publish_year": 1815},
                    {"key": "/works/OL31W", "title": "Emma (Annotated)", "author_name": ["Jane Austen"], "first_publish_year": 1815},
                ]
            }))
        if "openlibrary.org/works/OL30W.json" in req.full_url:
            return _Resp(json.dumps({"original_languages": [{"key": "/languages/eng"}]}))
        return _Resp(json.dumps({"items": [], "results": []}))

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    status, search_res = request(base, f"/api/classics/{book_id}/metadata/search", "POST", json.dumps({"query": "Emma"}).encode("utf-8"))
    assert status == 200
    assert len(search_res["candidates"]) == 2

    status, apply_res = request(base, f"/api/classics/{book_id}/metadata/apply", "POST", json.dumps({"candidate": search_res["candidates"][0]}).encode("utf-8"))
    assert status == 200
    assert apply_res["status"] == "enriched"
    assert "firstPublishedYear" in apply_res["updatedFields"]
    assert apply_res["metadata"]["firstPublishedYear"] == 1815
    assert apply_res["metadata"]["originalLanguage"] == "en"


def _make_five_chapter_epub():
    buf = io.BytesIO()
    chapters = [
        ("note", "<html><body><h1>Author Note</h1><p>A short prefatory note.</p></body></html>"),
        ("c1", f"<html><body><h1>Chapter 1</h1><p>{'alpha ' * 120}</p></body></html>"),
        ("c2", f"<html><body><h1>Chapter 2</h1><p>{'beta ' * 240}</p></body></html>"),
        ("c3", f"<html><body><h1>Chapter 3</h1><p>{'gamma ' * 240}</p></body></html>"),
        ("c4", f"<html><body><h1>Chapter 4</h1><p>{'delta ' * 120}</p></body></html>"),
    ]
    manifest = "".join(f'<item id="{n}" href="{n}.xhtml" media-type="application/xhtml+xml"/>' for n, _ in chapters)
    spine = "".join(f'<itemref idref="{n}"/>' for n, _ in chapters)
    opf = (f'<package xmlns="http://www.idpf.org/opf" version="2.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Five Chapters</dc:title><dc:language>en</dc:language></metadata>'
           f'<manifest>{manifest}</manifest><spine>{spine}</spine></package>')
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", opf)
        for n, html in chapters:
            zf.writestr(f"OEBPS/{n}.xhtml", html)
    buf.seek(0)
    return buf


def test_structure_update_interpolation_invariant_ids_and_reset(web, monkeypatch):
    base, _ = web
    book_id = upload(base, _make_five_chapter_epub().getvalue())["videoId"]
    _, before = request(base, f"/api/classics/{book_id}/chapters")
    orig_pairs = [(ch["chapterIndex"], ch["articleId"]) for ch in before]

    # Mark progress & translation/note metadata on physical chapter 3 before re-sectioning
    ch3_aid = before[2]["articleId"]
    st, unit = request(base, f"/api/reading/{ch3_aid}")
    assert st == 200
    assert request(base, f"/api/reading/{ch3_aid}/progress", "POST", json.dumps({"sentence_index": 0, "completed": True}).encode())[0] == 200

    # Manual override: Chapter 1 -> frontmatter via bodyStartChapter=2, rename, anchor P.3 and P.21
    payload = {
        "bodyStartChapter": 2,
        "bodyStartPage": 1,
        "wordsPerPage": 250,
        "chapters": [
            {"chapterIndex": 1, "section": "frontmatter", "customTitle": "Prelude"},
            {"chapterIndex": 2, "section": "body", "customTitle": "First Chapter", "customPageStart": "3"},
            {"chapterIndex": 5, "section": "body", "customPageStart": "21"},
        ],
    }
    st, res = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps(payload).encode())
    assert st == 200
    assert res["structure"]["mode"] == "manual"
    assert res["bodyChapters"] == 4
    assert res["frontmatterChapters"] == 1

    updated = res["chapters"]
    # Physical chapterIndex and articleId never change
    assert [(ch["chapterIndex"], ch["articleId"]) for ch in updated] == orig_pairs
    assert updated[0]["section"] == "frontmatter"
    assert updated[0]["displayTitle"] == "Prelude"
    assert updated[1]["bodyIndex"] == 1
    assert updated[1]["displayTitle"] == "First Chapter"
    assert updated[1]["pageStart"] == "3" and updated[1]["pageSource"] == "manual"
    assert updated[4]["pageStart"] == "21" and updated[4]["pageSource"] == "manual"
    # Chapters 3 & 4 interpolated monotonically between 3 and 21
    p2, p3, p4, p5 = [int(ch["pageStart"]) for ch in updated[1:5]]
    assert p2 < p3 < p4 < p5

    # Reading unit reflects new metadata while keeping saved completion progress
    st, after_unit = request(base, f"/api/reading/{ch3_aid}")
    assert st == 200
    assert after_unit["chapterSection"] == "body"
    assert after_unit["bodyIndex"] == 2
    assert after_unit["pageStart"] == updated[2]["pageStart"]
    assert after_unit["completedAt"] > 0

    # Reject removing all body chapters
    bad = {"chapters": [{"chapterIndex": i, "section": "hidden"} for i in range(1, 6)]}
    st, _ = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps(bad).encode())
    assert st == 400

    # Builtin classic rejected
    monkeypatch.setattr(classics, "BOOKS", [{"id": "pride", "title": "Pride", "author": "Austen", "chapters": [{"title": "Ch1", "paragraphs": ["Text."]}]}])
    st, _ = request(base, "/api/classics/pride/structure", "POST", json.dumps({"bodyStartPage": 1}).encode())
    assert st == 400

    # Reset auto restores automatic mode
    st, reset_res = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps({"resetAuto": True}).encode())
    assert st == 200
    assert reset_res["structure"]["mode"] == "auto"


def test_legacy_manifest_normalization_and_manual_save(web):
    base, tmp_path = web
    legacy_id = "b" + "a" * 32
    book_dir = tmp_path / "articles" / "_books" / legacy_id
    book_dir.mkdir(parents=True, exist_ok=True)
    aid1 = "legacy_book_ch1"
    aid2 = "legacy_book_ch2"
    manifest = {
        "id": legacy_id,
        "title": "Legacy Book",
        "author": "Old Author",
        "language": "en",
        "revision": "0" * 32,
        "sourceHash": "deadbeef1234",
        "totalChapters": 2,
        "chapters": [
            {"chapterIndex": 1, "title": "Copyright Notice", "wordCount": 60, "sentenceCount": 3, "articleId": aid1},
            {"chapterIndex": 2, "title": "Chapter 1", "wordCount": 300, "sentenceCount": 12, "articleId": aid2},
        ],
        "progress": {"lastChapterIndex": 1, "lastSentenceIndex": 0, "completedChapters": []},
        "importedAt": 1700000000,
    }
    (book_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    st, books = request(base, "/api/classics?summary=1")
    assert st == 200
    legacy = next(b for b in books if b["id"] == legacy_id)
    assert legacy["structure"]["mode"] == "auto"
    assert legacy["bodyChapters"] == 1
    assert legacy["frontmatterChapters"] == 1

    st, chapters = request(base, f"/api/classics/{legacy_id}/chapters")
    assert st == 200
    assert [ch["section"] for ch in chapters] == ["frontmatter", "body"]
    assert chapters[1]["pageStart"] == "1"

    st, res = request(
        base,
        f"/api/classics/{legacy_id}/structure",
        "POST",
        json.dumps({"bodyStartChapter": 1, "bodyStartPage": 5}).encode(),
    )
    assert st == 200
    assert [ch["section"] for ch in res["chapters"]] == ["body", "body"]
    assert res["chapters"][0]["pageStart"] == "5"
    assert res["chapters"][0]["articleId"] == aid1 and res["chapters"][1]["articleId"] == aid2


def test_prefetch_skips_hidden_and_overview_merges_progress_completed(web, monkeypatch):
    base, _ = web
    book_id = "b" + "c" * 32
    book_dir = book_importer.books_dir() / book_id
    book_dir.mkdir(parents=True, exist_ok=True)
    chapters = []
    for idx, (title, sec) in enumerate(
        [("Chapter 1", "body"), ("Contents", "hidden"), ("Chapter 2", "body"), ("Afterword", "backmatter")],
        1,
    ):
        aid = f"art_pref_{idx}"
        (reading.ARTICLES_DIR / f"{aid}.json").write_text(
            json.dumps({"id": aid, "title": title, "cues": [{"i": 0, "p": 0, "text": f"Text {idx}.", "zh": ""}],
                        "paragraphs": [f"Text {idx}."], "section": "classic", "bookId": book_id,
                        "chapterIndex": idx, "readAt": 0, "completedAt": 0}),
            encoding="utf-8",
        )
        chapters.append({"chapterIndex": idx, "title": title, "section": sec, "wordCount": 100, "sentenceCount": 1, "articleId": aid})
    (book_dir / "manifest.json").write_text(
        json.dumps({"id": book_id, "title": "Pref Book", "author": "Author", "language": "en",
                    "revision": "0" * 32, "sourceHash": "prefhash1234", "totalChapters": 4, "chapters": chapters}),
        encoding="utf-8",
    )
    (book_dir / "progress.json").write_text(
        json.dumps({"last_chapter_index": 3, "last_sentence_index": 0, "completed_chapters": [3]}),
        encoding="utf-8",
    )

    scheduled = []
    monkeypatch.setattr(reading, "schedule_enrichment", lambda aid, dic: scheduled.append(aid))
    classics.prefetch_next(SimpleNamespace(dic=object()), book_id, 1)
    assert scheduled == ["art_pref_3"]

    st, books = request(base, "/api/classics?summary=1")
    assert st == 200
    target = next(b for b in books if b["id"] == book_id)
    assert target["completedBodyChapters"] == 1
    assert target["completedChapters"] == 1


def test_structure_reset_auto_restores_defaults_and_body_start_preserves_backmatter(web):
    base, _ = web
    book_id = "b" + "d" * 32
    book_dir = book_importer.books_dir() / book_id
    book_dir.mkdir(parents=True, exist_ok=True)
    spec = [
        ("Preface", "frontmatter"),
        ("Chapter 1", "body"),
        ("Chapter 2", "body"),
        ("Afterword", "backmatter"),
        ("Contents", "hidden"),
    ]
    chapters = []
    for idx, (title, sec) in enumerate(spec, 1):
        aid = f"art_sr_{idx}"
        chapters.append({"chapterIndex": idx, "title": title, "section": sec, "wordCount": 250, "sentenceCount": 1, "articleId": aid})
    (book_dir / "manifest.json").write_text(
        json.dumps({"id": book_id, "title": "Struct Rules", "author": "Author", "language": "en",
                    "revision": "0" * 32, "sourceHash": "srhash1234", "totalChapters": 5,
                    "structure": {"mode": "manual", "bodyStartChapter": 2, "bodyStartPage": 1, "wordsPerPage": 250},
                    "chapters": chapters}),
        encoding="utf-8",
    )

    st, res = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps({"bodyStartChapter": 3}).encode())
    assert st == 200
    assert [ch["section"] for ch in res["chapters"]] == ["frontmatter", "frontmatter", "body", "backmatter", "hidden"]

    st, res = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps({"bodyStartChapter": 2}).encode())
    assert st == 200
    assert [ch["section"] for ch in res["chapters"]] == ["frontmatter", "body", "body", "backmatter", "hidden"]

    st, res = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps({"bodyStartPage": 10, "wordsPerPage": 400}).encode())
    assert st == 200
    assert (res["structure"]["bodyStartPage"], res["structure"]["wordsPerPage"]) == (10, 400)

    st, res = request(base, f"/api/classics/{book_id}/structure", "POST", json.dumps({"resetAuto": True}).encode())
    assert st == 200
    assert (res["structure"]["bodyStartPage"], res["structure"]["wordsPerPage"]) == (1, 250)
