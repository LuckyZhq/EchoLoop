import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from echoloop import book_importer, classics, periodicals, pipeline, reading, server

STATIC = Path(__file__).resolve().parents[1] / "src" / "echoloop" / "static"
CHROME = next((path for path in (
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
    str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
) if path and Path(path).is_file()), None)


def _write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def isolated_media_and_reading(tmp_path, monkeypatch):
    lib = tmp_path / "library"
    art = tmp_path / "articles"
    lib.mkdir()
    art.mkdir()
    monkeypatch.setattr(pipeline, "LIBRARY_DIR", lib)
    monkeypatch.setattr(server, "LIBRARY_DIR", lib)
    monkeypatch.setattr(server, "RECENT_PATH", lib / "recent.json")
    monkeypatch.setattr(reading, "ARTICLES_DIR", art)
    monkeypatch.setattr(classics, "BOOKS", [])
    return lib, art


def test_library_puts_recently_watched_videos_first(isolated_media_and_reading, monkeypatch):
    lib, _ = isolated_media_and_reading
    for vid, title, created in [
        ("vid_a", "Alpha Talk", 100),
        ("vid_b", "Beta Lecture", 300),
        ("vid_c", "Charlie Clip", 200),
    ]:
        _write_json(lib / vid / "data.json", {
            "id": vid, "title": title, "created": created, "duration": 120.0,
            "cues": [{"i": 0, "start": 0, "end": 2, "text": "Hi.", "zh": "嗨。", "marks": []}],
        })

    now = iter([400, 500])
    monkeypatch.setattr(server.time, "time", lambda: next(now))
    server.touch_recent("vid_c", 15.0)
    server.touch_recent("vid_a", 42.5)

    items = server.library_with_recent()
    assert [x["id"] for x in items] == ["vid_a", "vid_c", "vid_b"]
    assert items[0]["lastWatchedAt"] == 500.0
    assert items[0]["lastWatchedTime"] == 42.5
    assert items[2]["lastWatchedAt"] == 0.0


def test_out_of_order_recent_writes_keep_newest(isolated_media_and_reading, monkeypatch):
    lib, _ = isolated_media_and_reading
    _write_json(lib / "vid_seq" / "data.json", {
        "id": "vid_seq", "title": "Sequence", "created": 100, "duration": 120.0,
        "cues": [{"i": 0, "start": 0, "end": 2, "text": "Hi.", "zh": "嗨。", "marks": []}],
    })
    monkeypatch.setattr(server.time, "time", lambda: 500)
    server.touch_recent("vid_seq", 90.0, "tab-a", 5)
    server.touch_recent("vid_seq", 10.0, "tab-a", 4)
    assert server.load_recent()[0]["time"] == 90.0
    server.touch_recent("vid_seq", 5.0, "tab-a", 6)
    assert server.load_recent()[0]["time"] == 5.0
    server.touch_recent("vid_seq", 5.0, "tab-a", 6)
    assert server.load_recent()[0]["time"] == 5.0


def test_classics_overview_puts_recently_read_book_first(isolated_media_and_reading):
    _, art = isolated_media_and_reading
    book_alpha = "b" + "1" * 32
    book_beta = "b" + "2" * 32
    book_charlie = "b" + "3" * 32
    rev = "a" * 32
    for idx, (book_id, title, created) in enumerate([
        (book_alpha, "Alpha Book", 100),
        (book_beta, "Beta Book", 300),
        (book_charlie, "Charlie Book", 200),
    ]):
        aid = f"a{idx + 1:012x}"
        _write_json(art / "_books" / book_id / "manifest.json", {
            "id": book_id, "revision": rev, "title": title, "author": "Author", "accentColor": "#a7b6a6",
            "created": created,
            "chapters": [{"chapterIndex": 1, "title": "Ch 1", "articleId": aid, "wordCount": 10, "sentenceCount": 1}],
        })
        _write_json(reading.article_path(aid), {
            "id": aid, "title": "Ch 1", "section": "classic", "classicManaged": True,
            "bookId": book_id, "chapterIndex": 1, "cues": [],
        })

    # Make Alpha read via chapter progress, Charlie read even later via book progress.json
    _write_json(reading.article_path("a000000000001").parent / "progress.json", {"readAt": 1700000100.0})
    _write_json(book_importer.books_dir() / book_charlie / "progress.json", {
        "last_chapter_index": 1, "last_sentence_index": 3, "completed_chapters": [],
        "updated_at": "2026-11-29T12:00:00+00:00",
    })

    books = classics.overview(summary=True)
    # Recently read first (Charlie > Alpha), then unread (Beta)
    assert [b["id"] for b in books] == [book_charlie, book_alpha, book_beta]
    assert books[0]["lastReadAt"] > books[1]["lastReadAt"] > 0
    assert books[2]["lastReadAt"] == 0.0


def test_periodicals_and_custom_articles_put_recently_read_first(isolated_media_and_reading):
    _, art = isolated_media_and_reading
    # Periodicals index: Apple is newest published, Banana is oldest published but read most recently
    index = {}
    for aid, title, pub_ts, read_at in [
        ("a000000000011", "Apple News", 3000, 0),
        ("a000000000012", "Banana Essay", 1000, 9000.0),
        ("a000000000013", "Cherry Story", 2000, 5000.0),
    ]:
        index[aid] = {
            "id": aid, "title": title, "source_name": "Example", "category": "Tech",
            "source_url": f"https://example.com/{aid}", "published_ts": pub_ts,
            "content_cached": True, "word_count": 50,
        }
        _write_json(reading.article_path(aid), {
            "id": aid, "title": title, "section": "periodical", "created": pub_ts,
            "cues": [{"i": 0, "p": 0, "text": "Hello.", "zh": "你好。", "marks": [], "notes": []}],
        })
        if read_at:
            _write_json(reading.article_path(aid).parent / "progress.json", {"readAt": read_at})
    _write_json(art / "_periodicals.json", index)

    per = periodicals.overview()
    assert [p["title"] for p in per["periodicals"]] == ["Banana Essay", "Cherry Story", "Apple News"]

    # Custom articles: custom Alpha is oldest created but read most recently
    for aid, title, created, read_at in [
        ("a000000000021", "Alpha Custom", 100, 8000.0),
        ("a000000000022", "Beta Custom", 300, 0),
        ("a000000000023", "Charlie Custom", 200, 4000.0),
    ]:
        _write_json(reading.article_path(aid), {
            "id": aid, "title": title, "section": "custom", "created": created,
            "cues": [{"i": 0, "p": 0, "text": "Hello.", "zh": "你好。", "marks": [], "notes": []}],
        })
        if read_at:
            _write_json(reading.article_path(aid).parent / "progress.json", {"readAt": read_at})

    customs = [a for a in reading.list_articles(include_managed=False) if a["section"] == "custom"]
    assert [a["title"] for a in customs] == ["Alpha Custom", "Charlie Custom", "Beta Custom"]


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is required")
def test_reading_and_article_recent_order_in_browser(tmp_path):
    progress_posts = []

    check_reading = """
<output id="order-test">WAIT</output>
<script>
window.addEventListener("load", async () => {
  const out = document.querySelector("#order-test");
  try {
    for (let i = 0; i < 100 && !document.querySelector('[data-tab="classic"]'); i++) await new Promise(r => setTimeout(r, 25));
    document.querySelector('[data-tab="classic"]').click();
    for (let i = 0; i < 100 && !document.querySelector(".classic-card"); i++) await new Promise(r => setTimeout(r, 25));
    const titles = [...document.querySelectorAll(".classic-card .book-name")].map(el => el.textContent.trim());
    if (titles[0] !== "Charlie" || titles[1] !== "Alpha") throw new Error("unexpected classic order: " + JSON.stringify(titles));
    out.textContent = "PASS";
  } catch (e) {
    out.textContent = "FAIL: " + e.message;
  }
});
</script>
"""

    check_article = """
<output id="order-test">WAIT</output>
<script>
window.addEventListener("load", async () => {
  const out = document.querySelector("#order-test");
  try {
    for (let i = 0; i < 100 && !window.__progressPosted; i++) await new Promise(r => setTimeout(r, 25));
    if (!window.__progressPosted) throw new Error("opening non-classic article did not record readAt");
    out.textContent = "PASS";
  } catch (e) {
    out.textContent = "FAIL: " + e.message;
  }
});
</script>
"""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body, ctype):
            raw = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            route = self.path.split("?")[0]
            if route == "/reading":
                html = (STATIC / "reading.html").read_text(encoding="utf-8").replace("</body>", check_reading + "</body>")
                return self._send(html, "text/html; charset=utf-8")
            if route == "/reading/a000000000011":
                html = (STATIC / "article.html").read_text(encoding="utf-8").replace("</head>", '<script>window.__progressPosted=false;</script></head>').replace("</body>", check_article + "</body>")
                return self._send(html, "text/html; charset=utf-8")
            if route.startswith("/static/"):
                f = STATIC / route.removeprefix("/static/")
                return self._send(f.read_bytes(), "text/css" if f.suffix == ".css" else "application/javascript; charset=utf-8")
            if route == "/api/classics":
                return self._send(json.dumps([
                    {"id": "b_alpha", "title": "Alpha", "author": "A", "accentColor": "#a7b6a6", "totalChapters": 2, "completedChapters": 0, "lastReadChapterId": None},
                    {"id": "b_charlie", "title": "Charlie", "author": "C", "accentColor": "#a7b6a6", "totalChapters": 2, "completedChapters": 0, "lastReadChapterId": None},
                ]), "application/json")
            if route == "/api/classics/b_alpha/progress":
                return self._send(json.dumps({"book_id": "b_alpha", "last_chapter_index": 1, "last_sentence_index": 0, "completed_chapters": [], "updated_at": "2026-11-28T10:00:00+00:00"}), "application/json")
            if route == "/api/classics/b_charlie/progress":
                return self._send(json.dumps({"book_id": "b_charlie", "last_chapter_index": 1, "last_sentence_index": 0, "completed_chapters": [], "updated_at": "2026-11-29T10:00:00+00:00"}), "application/json")
            if route == "/api/reading/a000000000011":
                return self._send(json.dumps({
                    "id": "a000000000011", "title": "News Article", "section": "periodical", "translator": "local",
                    "cues": [{"i": 0, "p": 0, "text": "Hello world.", "zh": "你好世界。", "marks": [], "notes": []}],
                }), "application/json")
            defaults = {
                "/api/language": {"native": "zh-CN", "ui": "zh-CN", "confirmed": True, "nativeOptions": {"zh-CN": "简体中文"}, "uiOptions": {"zh-CN": "简体中文"}, "englishNames": {"zh-CN": "Simplified Chinese"}, "rtl": []},
                "/api/settings": {"engine": "local", "model": ""},
                "/api/periodicals": {"categories": [], "periodicals": [], "total": 0, "syncing": False},
                "/api/reading": [],
                "/api/sidebar": {"recent": [], "mistakes": 0, "review": 0},
                "/api/wordbook/ids": [],
                "/api/known": [],
                "/api/reading/a000000000011/highlights": [],
            }
            return self._send(json.dumps(defaults.get(route, {})), "application/json")

        def do_POST(self):
            route = self.path.split("?")[0]
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or "{}")
            if route == "/api/reading/a000000000011/progress":
                progress_posts.append(body)
                return self._send(json.dumps({"readAt": time.time()}), "application/json")
            return self._send("{}", "application/json")

        def log_message(self, *_):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{httpd.server_port}"
        res_reading = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
            f"--user-data-dir={tmp_path / 'chrome-reading'}",
            "--virtual-time-budget=4000", "--dump-dom", f"{base}/reading",
        ], capture_output=True, text=True, encoding="utf-8", timeout=25)
        assert res_reading.returncode == 0, res_reading.stderr
        assert '<output id="order-test">PASS</output>' in res_reading.stdout, res_reading.stdout

        # Also inspect article.js non-classic progress ping cleanly via node or real server POST check
        res_article = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
            f"--user-data-dir={tmp_path / 'chrome-article'}",
            "--virtual-time-budget=4000", "--dump-dom", f"{base}/reading/a000000000011",
        ], capture_output=True, text=True, encoding="utf-8", timeout=25)
        assert res_article.returncode == 0, res_article.stderr
        assert progress_posts and progress_posts[0].get("completed") is False, f"expected readAt progress POST, got {progress_posts}"
    finally:
        httpd.shutdown()


def test_classics_completed_chapter_survives_stale_sequence(tmp_path, monkeypatch):
    book_id = "b" + "0" * 31
    chapters = [{"chapterIndex": 1, "articleId": None}, {"chapterIndex": 2, "articleId": None}]
    current = {"last_chapter_index": 2, "last_sentence_index": 5, "completed_chapters": [], "client_session": "tab-a", "client_seq": 10}
    monkeypatch.setattr(classics, "book_chapters", lambda bid: chapters)
    monkeypatch.setattr(classics, "book_progress", lambda bid: dict(current))
    monkeypatch.setattr(book_importer, "books_dir", lambda: tmp_path)
    def _write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    monkeypatch.setattr(book_importer, "_json_write", _write)

    stale = {"completed_chapter": 1, "client_session": "tab-a", "client_seq": 3}
    result = classics.update_book_progress(book_id, stale)
    assert 1 in result["completed_chapters"]
    assert result["last_chapter_index"] == 2
