"""Reading: pasted articles are split into paragraphs and sentences."""
import copy
import json
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.request import Request, urlopen

import pytest

from echoloop import annotate, book_importer, periodicals, pipeline, reading, server
from echoloop.reading import ARTICLE_ID, new_id, split_sentences


def _sample_book():
    return {"id": "sample-classic", "title": "Sample", "chapters": [
        {"chapterIndex": 1, "title": "Chapter 1",
         "text": "It is a truth universally acknowledged that a person may learn."},
        {"chapterIndex": 2, "title": "Chapter 2", "text": "The next chapter begins."},
    ]}


def test_paragraphs_and_sentences():
    cues = split_sentences("Parks matter. They reduce stress.\n\nHowever, cities grow fast.")
    assert [(c["p"], c["text"]) for c in cues] == [
        (0, "Parks matter."), (0, "They reduce stress."), (1, "However, cities grow fast."),
    ]
    assert [c["i"] for c in cues] == [0, 1, 2]


def test_single_line_breaks_start_new_paragraphs_and_blank_lines_are_skipped():
    cues = split_sentences("First line.\nSecond line.\n\n\n   \nThird line.")
    assert [c["p"] for c in cues] == [0, 1, 2]


def test_article_ids_are_safe_path_names():
    aid = new_id()
    assert ARTICLE_ID.match(aid)
    assert not ARTICLE_ID.match("../library")


def test_article_summary_uses_article_sources_and_excludes_saved_words(tmp_path, monkeypatch):
    from echoloop import reading, words

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path)
    monkeypatch.setattr(words, "load", lambda: [
        {"en": "alpha", "articleId": "a000000000001", "status": "learning"},
        {"en": "beta", "articleId": "other", "status": "learning"},
    ])
    monkeypatch.setattr(words, "load_sentences", lambda: [
        {"articleId": "a000000000001"}, {"articleId": "other"},
    ])
    reading.save_article({"id": "a000000000001", "cues": [{
        "i": 0, "notes": {"w:alpha": {"type": "word", "en": "alpha", "rank": 1},
                          "w:beta": {"type": "word", "en": "beta", "rank": 2},
                          "w:gamma": {"type": "word", "en": "gamma", "rank": 3}},
    }]})
    summary = reading.article_summary("a000000000001")
    assert summary["saved_word_count"] == summary["saved_sentence_count"] == 1
    assert [item["en"] for item in summary["recommended_words"]] == ["gamma"]


def test_old_articles_are_reannotated_and_saved(tmp_path, monkeypatch):
    from echoloop import reading
    from echoloop.annotate import ANNOTATION_VERSION
    from echoloop.dictionary import Dictionary

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path)
    old = {"id": "a000000000001", "title": "t", "annotation": 1,
           "cues": [{"i": 0, "p": 0, "text": "Cities must mitigate congestion.", "zh": "城市必须缓解拥堵。"}]}
    reading.save_article(old)
    data = reading.ensure_article_annotation(reading.load_article(old["id"]), Dictionary())
    assert data["annotation"] == ANNOTATION_VERSION
    assert "gl" in data["cues"][0] and "marks" in data["cues"][0]
    assert reading.load_article(old["id"])["annotation"] == ANNOTATION_VERSION  # written back to disk


def test_sections_preserve_legacy_articles_and_reading_progress(tmp_path, monkeypatch):
    from echoloop import classics, reading

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path)
    monkeypatch.setattr(classics, "BOOKS", [_sample_book()])
    legacy = [
        {"id": "a000000000001", "title": "Legacy", "graded": "legacy-seed", "level": "cet4"},
        {"id": "a000000000002", "title": "Generated", "level": "cet6", "ai": True},
        {"id": "a000000000003", "title": "Pasted"},
    ]
    for article in legacy:
        reading.save_article(article)
    articles = {article["id"]: article for article in reading.list_articles()}
    assert articles[legacy[0]["id"]]["section"] == "periodical"
    assert articles[legacy[1]["id"]]["section"] == articles[legacy[2]["id"]]["section"] == "custom"

    book = classics.BOOKS[0]
    first, second = book["chapters"][:2]
    for chapter, aid in ((first, "a000000000004"), (second, "a000000000005")):
        reading.save_article({"id": aid, "title": chapter["title"], "section": "classic",
                              "bookId": book["id"], "chapterIndex": chapter["chapterIndex"]})
    data_path = reading.article_path("a000000000004")
    original = data_path.read_bytes()
    times = iter((100, 101, 102, 103))
    monkeypatch.setattr(reading.time, "time", lambda: next(times))
    reading.mark_progress("a000000000004")
    assert classics.overview()[0]["lastReadChapterId"] == "a000000000004"
    assert classics.overview()[0]["completedChapters"] == 0
    reading.mark_progress("a000000000004", completed=True)
    reading.mark_progress("a000000000005")
    overview = classics.overview()[0]
    assert overview["lastReadChapterId"] == "a000000000005"
    assert overview["completedChapters"] == 1
    assert [bool(chapter["completedAt"]) for chapter in overview["chapters"]] == [True, False]
    assert data_path.read_bytes() == original
    assert reading.mark_progress(legacy[1]["id"], completed=True)["completedAt"]


def test_classic_open_reuses_article_and_running_job(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import threading
    from echoloop import classics, reading

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path)
    monkeypatch.setattr(classics, "BOOKS", [_sample_book()])
    book = classics.BOOKS[0]
    index = book["chapters"][0]["chapterIndex"]
    key = f"classic:{book['id']}:{index}"
    job = SimpleNamespace(url=key, stage="translating", to_json=lambda: {"id": "job-1"})
    pipeline = SimpleNamespace(jobs={"job-1": job}, _jobs_lock=threading.Lock())
    assert classics.open_chapter(pipeline, book["id"], index) == {"job": {"id": "job-1"}}
    reading.save_article({"id": "a000000000001", "section": "classic",
                          "bookId": book["id"], "chapterIndex": index})
    assert classics.open_chapter(pipeline, book["id"], index) == {"articleId": "a000000000001"}
    assert classics.open_chapter(pipeline, book["id"], 999) == {"error": "not found"}


def test_new_classic_chapter_uses_article_pipeline(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace
    from echoloop import annotate, classics, meanings, pipeline, reading, settings, translate, usage

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path)
    monkeypatch.setattr(classics, "BOOKS", [_sample_book()])
    monkeypatch.setattr(settings, "load_settings", lambda: SimpleNamespace(engine="local", model="test"))
    monkeypatch.setattr(pipeline, "learner_language", lambda: "zh-CN")
    monkeypatch.setattr(translate, "translate_cues", lambda *args, **kwargs: "local")
    monkeypatch.setattr(annotate, "annotate_cues", lambda *args, **kwargs: None)
    monkeypatch.setattr(meanings, "fill_notes", lambda *args, **kwargs: None)
    monkeypatch.setattr(usage, "snapshot", lambda: {})
    monkeypatch.setattr(usage, "since", lambda _before: {})
    monkeypatch.setattr(usage, "describe", lambda _usage: "")
    worker = pipeline.Pipeline(None)
    book = classics.BOOKS[0]
    chapter = book["chapters"][0]
    result = classics.open_chapter(worker, book["id"], chapter["chapterIndex"])
    job = worker.jobs[result["job"]["id"]]
    deadline = time.monotonic() + 5
    while job.stage not in ("done", "error") and time.monotonic() < deadline:
        time.sleep(.01)
    assert job.stage == "done", job.error
    article = reading.load_article(job.video_id)
    assert article["section"] == "classic"
    assert (article["bookId"], article["chapterIndex"]) == (book["id"], chapter["chapterIndex"])
    assert article["cues"][0]["text"].startswith("It is a truth universally acknowledged")
    assert classics.open_chapter(worker, book["id"], chapter["chapterIndex"]) == {"articleId": job.video_id}


def test_reading_highlights_crud_and_http(tmp_path, monkeypatch):
    import json
    import threading
    from http.server import ThreadingHTTPServer
    from types import SimpleNamespace
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from echoloop import reading, server

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path)
    aid = "a000000000009"
    reading.save_article({
        "id": aid,
        "title": "Highlight Test",
        "cues": [{"i": 0, "p": 0, "text": "His mama had taken the old path."}],
    })

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"

    def call(path, method="GET", payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Origin": base, "Content-Type": "application/json"} if payload is not None or method != "GET" else {}
        req = Request(base + path, method=method, data=data, headers=headers)
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    try:
        status, items = call(f"/api/reading/{aid}/highlights")
        assert status == 200 and items == []

        status, created = call(f"/api/reading/{aid}/highlights", "POST", {
            "cueIndex": 0, "start": 0, "end": 18, "text": "His mama had taken", "color": "yellow", "note": "重点短语",
        })
        assert status == 200
        assert created["id"].startswith("hl_")
        assert created["color"] == "yellow"
        assert created["note"] == "重点短语"

        status, updated = call(f"/api/reading/{aid}/highlights", "POST", {
            "id": created["id"], "color": "purple", "note": "思考批注",
        })
        assert status == 200
        assert updated["id"] == created["id"]
        assert updated["color"] == "purple"
        assert updated["note"] == "思考批注"
        assert updated["createdAt"] == created["createdAt"]

        status, bad = call(f"/api/reading/{aid}/highlights", "POST", {
            "cueIndex": 0, "start": 0, "end": 3, "text": "His", "color": "orange",
        })
        assert status == 400 and "error" in bad

        status, items = call(f"/api/reading/{aid}/highlights")
        assert status == 200 and len(items) == 1 and items[0]["color"] == "purple"

        status, deleted = call(f"/api/reading/{aid}/highlights/{created['id']}", "DELETE")
        assert status == 200 and deleted == {"ok": True}

        status, items = call(f"/api/reading/{aid}/highlights")
        assert status == 200 and items == []

        assert reading.load_article(aid) is not None
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.fixture
def article_store(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    return tmp_path


def _seed_article(article):
    path = reading.article_path(article["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(article), encoding="utf-8")


def _old_article(**fields):
    return {
        "id": "a000000000001", "title": "Sample", "section": "custom",
        "updated_at": "2000-01-01T00:00:00+00:00",
        "cues": [{"i": 0, "p": 0, "text": "A sample sentence."}],
        **fields,
    }


def test_save_article_returns_persisted_copy_without_mutating_input(article_store):
    article = _old_article()
    original = copy.deepcopy(article)

    saved = reading.save_article(article)

    assert article == original
    assert saved is not article
    assert saved == reading.load_article(article["id"])
    assert saved == json.loads(reading.article_path(article["id"]).read_text(encoding="utf-8"))
    assert saved["updated_at"] != original["updated_at"]


def test_retry_enrichment_returns_record_just_written(article_store):
    article = _old_article(section="periodical", content_status="failed", error_reason="enrichment_failed")
    _seed_article(article)

    # A missing dictionary keeps the real scheduler idle so it cannot race the assertion.
    returned = reading.retry_enrichment(article["id"], dic=None)

    assert returned == reading.load_article(article["id"])
    assert returned["updated_at"] != article["updated_at"]
    assert returned["content_status"] == "raw_ready"
    assert returned["error_reason"] is None


def test_annotation_upgrade_returns_record_just_written(article_store, monkeypatch):
    article = _old_article(annotation=0)
    _seed_article(article)

    def annotate_cues(cues, dic, lang):
        cues[0]["marks"] = [{"s": 0, "e": 1, "type": "word", "key": "w:a"}]

    monkeypatch.setattr(annotate, "annotate_cues", annotate_cues)
    returned = reading.ensure_article_annotation(article, dic=None)

    assert returned == reading.load_article(article["id"])
    assert returned["updated_at"] != article["updated_at"]
    assert returned["annotation"] == annotate.ANNOTATION_VERSION
    assert returned["cues"][0]["marks"]


@pytest.fixture
def chapter(article_store):
    book_id, revision, aid = "b" + "1" * 32, "2" * 32, "a" + "3" * 12
    manifest = {"id": book_id, "revision": revision, "chapters": [{"chapterIndex": 1}]}
    path = book_importer.books_dir() / book_id / "manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    _seed_article({"id": aid, "classicManaged": True, "bookId": book_id, "chapterIndex": 1})
    return _old_article(id=aid, section="classic", bookId=book_id,
                        chapterIndex=1, classicRevision=revision)


def test_save_chapter_returns_record_written_to_active_revision(chapter):
    saved = book_importer.save_chapter(chapter)

    assert saved == book_importer.load_chapter(chapter["bookId"], chapter["chapterIndex"])
    assert saved == chapter


@pytest.mark.parametrize("legacy_none_return", [False, True])
def test_classic_article_save_returns_persisted_record(chapter, monkeypatch, legacy_none_return):
    if legacy_none_return:
        save_chapter = book_importer.save_chapter

        def save_without_return(data):
            save_chapter(data)
            return None

        monkeypatch.setattr(book_importer, "save_chapter", save_without_return)
    original = copy.deepcopy(chapter)

    saved = reading.save_article(chapter)

    assert chapter == original
    assert saved == reading.load_article(chapter["id"])
    assert saved == book_importer.load_chapter(chapter["bookId"], chapter["chapterIndex"])
    assert saved["updated_at"] != original["updated_at"]


def test_classic_article_save_returns_chapter_saver_result(chapter, monkeypatch):
    save_chapter = book_importer.save_chapter
    original = copy.deepcopy(chapter)
    chapter_timestamp = "2040-01-02T03:04:05+00:00"

    def save_with_new_timestamp(data):
        return save_chapter({**data, "updated_at": chapter_timestamp})

    monkeypatch.setattr(book_importer, "save_chapter", save_with_new_timestamp)
    returned = reading.save_article(chapter)

    assert chapter == original
    assert returned == reading.load_article(chapter["id"])
    assert returned == book_importer.load_chapter(chapter["bookId"], chapter["chapterIndex"])
    assert returned["updated_at"] == chapter_timestamp


@pytest.fixture
def periodical_store(article_store, monkeypatch):
    monkeypatch.setattr(periodicals, "DATA_DIR", article_store / "periodicals")
    monkeypatch.setattr(pipeline, "learner_language", lambda: "zh-CN")
    monkeypatch.setattr(reading, "split_sentences", lambda text: [{"i": 0, "p": 0, "text": text}])
    return article_store


def _periodical_meta(url):
    aid = periodicals.article_id_for_url(url)
    return aid, {
        "id": aid, "title": "Example", "source_name": "Example News", "source_url": url,
        "category": "news", "content_cached": False,
    }


def test_manual_periodical_returns_record_just_written(periodical_store):
    aid, meta = _periodical_meta("https://example.com/manual")
    periodicals._save_index({aid: meta})

    returned = periodicals.save_manual_content(aid, "An English paragraph.")

    assert returned == reading.load_article(aid)
    assert returned["updated_at"]
    assert returned["content_status"] == "raw_ready"


def test_fetched_periodical_returns_record_just_written(periodical_store, monkeypatch):
    aid, meta = _periodical_meta("https://example.com/article")
    paragraph = "Researchers report progress on climate policy and public health. " * 10
    meta.update({
        "source_id": "sample", "cover_image_url": "https://example.com/cover.jpg",
        "rss_content_html": "".join(f"<p>{paragraph}</p>" for _ in range(3)),
    })
    periodicals._save_index({aid: meta})
    monkeypatch.setattr(periodicals, "SOURCES", [{"id": "sample", "strategy": "rss_prefer"}])
    monkeypatch.setattr(periodicals, "schedule_images", lambda aid: None)

    returned = periodicals.fetch_and_cache_article(aid, dic=None)

    assert returned == reading.load_article(aid)
    assert returned["updated_at"]
    assert returned["content_status"] == "raw_ready"
    assert returned["wordCount"] >= 200


def test_manual_periodical_http_response_matches_persisted_record(periodical_store):
    aid, meta = _periodical_meta("https://example.com/manual-http")
    periodicals._save_index({aid: meta})
    app = SimpleNamespace(dic=None, pipeline=None)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_port}"
        request = Request(base + f"/api/periodicals/{aid}/manual_content", method="POST",
                          data=json.dumps({"content": "An English paragraph."}).encode("utf-8"),
                          headers={"Content-Type": "application/json", "Origin": base})
        with urlopen(request, timeout=5) as response:
            assert response.status == 200
            returned = json.load(response)
        stored = reading.load_article(aid)
        assert returned == reading.as_reading_unit(stored)
        assert returned["updated_at"] == stored["updated_at"]
        assert returned["sentences"][0]["text"] == "An English paragraph."
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


@pytest.fixture
def reading_http_server(article_store, monkeypatch):
    monkeypatch.setattr(reading, "schedule_enrichment", lambda *args: None)
    app = SimpleNamespace(dic=None, pipeline=None)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def test_http_get_reannotation_returns_persisted_timestamp(reading_http_server, monkeypatch):
    article = _old_article(annotation=0)
    _seed_article(article)
    monkeypatch.setattr(annotate, "annotate_cues", lambda cues, dic, lang: cues[0].update({"marks": []}))

    with urlopen(reading_http_server + f"/api/reading/{article['id']}", timeout=5) as response:
        assert response.status == 200
        returned = json.load(response)

    stored = reading.load_article(article["id"])
    assert returned == reading.as_reading_unit(stored)
    assert returned["updated_at"] == stored["updated_at"] != article["updated_at"]
    assert returned["annotation"] == annotate.ANNOTATION_VERSION


def test_http_retry_enrichment_returns_persisted_timestamp(reading_http_server):
    article = _old_article(section="periodical", content_status="failed", error_reason="enrichment_failed")
    _seed_article(article)
    request = Request(reading_http_server + f"/api/periodicals/{article['id']}/retry", method="POST",
                      data=b"{}", headers={"Content-Type": "application/json", "Origin": reading_http_server})

    with urlopen(request, timeout=5) as response:
        assert response.status == 200
        returned = json.load(response)

    stored = reading.load_article(article["id"])
    assert returned == reading.as_reading_unit(stored)
    assert returned["updated_at"] == stored["updated_at"] != article["updated_at"]
    assert returned["content_status"] == "raw_ready"
    assert returned["error_reason"] is None
