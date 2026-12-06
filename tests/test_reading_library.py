"""Exercise the reading library and chapter navigation in a browser."""
import copy
import json
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest

from echoloop import classics, reading
from echoloop.config import STATIC_DIR

CHROME = (shutil.which("chrome") or shutil.which("chromium") or
          next((str(path) for path in [
              Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
              Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
          ] if path.exists()), None))

LIST_CHECK = r"""
<script>
const check = (condition, message) => { if (!condition) throw Error(message); };
const waitFor = async (fn) => {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (fn()) return;
    await new Promise(resolve => setTimeout(resolve, 30));
  }
  throw Error("timed out");
};
window.addEventListener("load", async () => {
  try {
    await waitFor(() => document.querySelectorAll("#tabs button").length === 3);
    check(document.querySelector("#levelHint").textContent.includes("全部 · 3 篇"), "all periodicals");
    check(!document.querySelector("#writeForm"), "removed generation form");
    check(document.querySelectorAll("#graded .graded-card").length === 3, "periodical cards");
    check(document.querySelector('#graded [data-open="passage-1"]'), "uncached periodical entry");
    document.querySelector('[data-topic="科技与生活"]').click();
    check(document.querySelector("#levelHint").textContent.includes("科技与生活 · 1 篇"), "topic filter");
    document.querySelector('[data-tab="mine"]').click();
    await waitFor(() => document.querySelector("#list").textContent.includes("Generated article"));
    check(!document.querySelector("#list").textContent.includes("Built in"), "custom only");
    check(document.querySelector("#list").textContent.includes("AI 写的"), "generated article badge");
    check(!document.querySelector("#form").closest("#minePanel").hidden, "manual article form");
    document.querySelector("#form").requestSubmit();
    check(document.querySelector("#formErr").textContent.includes("请先粘贴"), "manual article validation");
    document.querySelector('[data-tab="classic"]').click();
    const shelf = document.querySelector(".bookshelf");
    check(shelf.children.length === 5, "book cards");
    const columns = getComputedStyle(shelf).gridTemplateColumns.split(" ").length;
    check(columns === (innerWidth <= 700 ? 2 : innerWidth <= 1100 ? 3 : 4), "responsive columns " + columns);
    const cover = document.querySelector(".book-cover").getBoundingClientRect();
    check(Math.abs(cover.width / cover.height - 2 / 3) < .02, "cover ratio");
    check(document.documentElement.scrollWidth <= innerWidth + 1, "horizontal overflow");
    const card = id => document.querySelector(`[data-book="${id}"]`).closest(".classic-card");
    const mainAction = () => document.querySelector("#bookDetail .book-detail-info .primary");
    check(card("book-first").querySelector(".book-resume").dataset.chapter === "1", "resume current chapter");
    check(card("book-next").querySelector(".book-resume").dataset.chapter === "2", "resume next chapter");
    check(card("book-complete").querySelector(".book-resume").textContent.includes("重新开始阅读"), "restart after all read");
    check(card("book-new").querySelector(".book-resume").textContent.includes("开始阅读"), "start before reading");
    check(card("book-skipped").querySelector(".book-resume").dataset.chapter === "1", "resume missed chapter");
    check(document.querySelector("#classicPanel").firstElementChild.id === "classicJob", "visible progress placement");
    card("book-next").querySelector(".book-resume").click();
    await waitFor(() => document.querySelector("#classicJob").textContent.includes("test next chapter"));
    document.querySelector("#classicJob").textContent = "";
    document.querySelector("#classicJob").hidden = true;
    document.querySelector('[data-book="book-next"]').click();
    await waitFor(() => mainAction()?.dataset.chapter === "2");
    check(new URL(location.href).searchParams.get("book") === "book-next", "book URL");
    check(new URL(location.href).searchParams.get("retain") === "yes", "unrelated URL parameter");
    check(mainAction().dataset.chapter === "2" && mainAction().textContent.includes("第 2 章"), "detail resumes next");
    document.querySelector("[data-bookshelf]").click();
    check(!new URL(location.href).searchParams.has("book"), "bookshelf clears URL");
    document.querySelector('[data-book="book-complete"]').click();
    await waitFor(() => mainAction()?.textContent.includes("重新开始阅读"));
    check(mainAction().dataset.chapter === "1" && mainAction().textContent.includes("重新开始阅读"), "restart completed book");
    document.querySelector('[data-tab="mine"]').click();
    check(!new URL(location.href).searchParams.has("book"), "tab clears URL");
    document.querySelector('[data-tab="classic"]').click();
    check(!document.querySelector("#bookshelf").hidden && document.querySelector("#bookDetail").hidden, "tab returns to shelf");
    document.querySelector("[data-book]").click();
    await waitFor(() => mainAction()?.textContent.includes("继续阅读"));
    check(new URL(location.href).searchParams.get("book") === "book-first", "book URL on detail");
    check(document.querySelectorAll(".chapter-row").length === 2, "chapter directory");
    check(document.querySelector(".chapter-list").textContent.includes("正在读"), "reading status");
    document.querySelector('.chapter-row[data-chapter="2"]').click();
    check(!document.querySelector("#classicJob").hidden, "progress appears immediately");
    await waitFor(() => document.querySelector("#classicJob").textContent.includes("test next chapter"));
    document.body.insertAdjacentHTML("beforeend", '<output id="library-test">PASS</output>');
  } catch (error) {
    document.body.insertAdjacentHTML("beforeend", `<output id="library-test">FAIL: ${error.message}</output>`);
  }
});
</script>
"""

ARTICLE_CHECK = r"""
<script>
window.addEventListener("load", async () => {
  try {
    for (let attempt = 0; attempt < 100 && document.querySelector("#chapterNav").hidden; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    if (document.querySelector("#chapterNav").hidden) throw Error("chapter navigation");
    if (!document.querySelector("#readingBack").href.includes("?book=")) throw Error("return to directory");
    if (!document.querySelector('[data-chapter=""]').disabled) throw Error("first chapter boundary");
    document.querySelector("#chapterComplete").click();
    for (let attempt = 0; attempt < 100 && !document.querySelector("#chapterComplete").disabled; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    if (!document.querySelector("#chapterComplete").disabled) throw Error("complete chapter");
    document.querySelector('#chapterNav [data-chapter="2"]').click();
    for (let attempt = 0; attempt < 100 && !document.querySelector("#chapterStatus").textContent.includes("test next chapter"); attempt++) {
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    if (!document.querySelector("#chapterStatus").textContent.includes("test next chapter")) throw Error("next chapter");
    document.body.insertAdjacentHTML("beforeend", '<output id="library-test">PASS</output>');
  } catch (error) {
    document.body.insertAdjacentHTML("beforeend", `<output id="library-test">FAIL: ${error.message}</output>`);
  }
});
</script>
"""

SCROLL_CHECK = r"""
<script>
window.addEventListener("load", async () => {
  try {
    for (let attempt = 0; attempt < 100 && document.querySelector("#chapterNav").hidden; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    const button = document.querySelector("#chapterComplete");
    if (!button) throw Error("chapter navigation");
    document.body.style.minHeight = `${innerHeight + 70}px`;
    window.scrollTo(0, 30);
    await new Promise(resolve => setTimeout(resolve, 100));
    const last = document.querySelector("#body .para:last-child .sent:last-child");
    if (!(scrollY > 0 && scrollY <= 80 && last.getBoundingClientRect().bottom <= innerHeight)) throw Error("small scroll setup");
    if (button.disabled) throw Error("small scroll marked chapter read");
    const spacer = document.createElement("div");
    spacer.style.height = "1200px";
    document.querySelector("#body").prepend(spacer);
    last.scrollIntoView({block: "end"});
    for (let attempt = 0; attempt < 100 && !button.disabled; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    if (!(scrollY > 80 && button.disabled)) throw Error("long scroll did not mark chapter read");
    document.body.insertAdjacentHTML("beforeend", '<output id="library-test">PASS</output>');
  } catch (error) {
    document.body.insertAdjacentHTML("beforeend", `<output id="library-test">FAIL: ${error.message}</output>`);
  }
});
</script>
"""

DEEP_LINK_CHECK = r"""
<script>
window.addEventListener("load", async () => {
  try {
    for (let attempt = 0; attempt < 100 && document.querySelector("#bookDetail").hidden; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    const action = document.querySelector("#bookDetail .book-detail-info .primary");
    if (!action || action.dataset.bookId !== "book-next" || action.dataset.chapter !== "2") throw Error("deep link restore");
    document.querySelector('[data-tab="classic"]').dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowRight", bubbles: true}));
    const query = new URL(location.href).searchParams;
    if (query.has("book") || query.get("keep") !== "yes") throw Error("keyboard tab URL");
    document.body.insertAdjacentHTML("beforeend", '<output id="library-test">PASS</output>');
  } catch (error) {
    document.body.insertAdjacentHTML("beforeend", `<output id="library-test">FAIL: ${error.message}</output>`);
  }
});
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is required")
@pytest.mark.parametrize("width", [1440, 900, 500])
def test_library_chapter_flow_and_responsive_layout(width, tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    books = classics.overview()
    first = {
        "id": "book-first", "title": "Pride and Prejudice", "zhTitle": "傲慢与偏见",
        "author": "Jane Austen", "cover": "", "description": "", "accentColor": "#a7b6a6",
        "source": "", "totalChapters": 2, "wordCount": 20, "completedChapters": 0,
        "lastReadChapterId": None,
        "chapters": [
            {"chapterIndex": 1, "title": "Chapter 1", "wordCount": 10,
             "articleId": None, "readAt": 0, "completedAt": 0},
            {"chapterIndex": 2, "title": "Chapter 2", "wordCount": 10,
             "articleId": None, "readAt": 0, "completedAt": 0},
        ],
    }
    books.append(first)
    first["chapters"][0].update(articleId="a000000000001", readAt=100)
    first["lastReadChapterId"] = "a000000000001"
    next_book = copy.deepcopy(first)
    next_book.update(id="book-next", completedChapters=1)
    next_book["chapters"][0]["completedAt"] = 101
    complete = copy.deepcopy(next_book)
    complete.update(id="book-complete", completedChapters=2, lastReadChapterId="a000000000002")
    complete["chapters"][1].update(articleId="a000000000002", readAt=102, completedAt=103)
    new_book = copy.deepcopy(first)
    new_book.update(id="book-new", lastReadChapterId=None)
    new_book["chapters"][0].update(articleId=None, readAt=0)
    skipped = copy.deepcopy(complete)
    skipped.update(id="book-skipped", completedChapters=1)
    skipped["chapters"][0]["completedAt"] = 0
    books.extend([next_book, complete, new_book, skipped])
    resume_indices = {"book-first": 0, "book-next": 1, "book-skipped": 0}
    summaries = [{**{key: value for key, value in book.items() if key != "chapters"},
                  "resumeChapter": book["chapters"][resume_indices[book["id"]]]
                  if book["id"] in resume_indices else None} for book in books]
    periodicals = [
        {"id": f"passage-{index}", "title": f"Title {index}", "section": "periodical",
         "category": topic, "topic": topic, "sourceName": "Example", "contentCached": False,
         "fetchStatus": "meta_only", "wordCount": 100, "articleId": None}
        for index, topic in enumerate(["消费与环境", "科技与生活", "消费与环境"])
    ]
    article = {
        "id": "a000000000001", "title": "Chapter 1", "section": "classic",
        "bookId": first["id"], "chapterIndex": 1, "wordCount": 10, "translator": "local",
        "cues": [{"i": 0, "p": 0, "text": "A short chapter.", "zh": "一段短文。", "marks": [], "notes": []}],
    }
    calls = []
    get_routes = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlparse(self.path).path
            get_routes.append(route)
            if route == "/reading":
                query = urlparse(self.path).query
                script = DEEP_LINK_CHECK if "deep=yes" in query else LIST_CHECK
                content = (STATIC_DIR / "reading.html").read_text(encoding="utf-8").replace("</body>", script + "</body>")
                return self.send(content, "text/html; charset=utf-8")
            if route == "/reading/a000000000001":
                script = SCROLL_CHECK if "scroll=yes" in urlparse(self.path).query else ARTICLE_CHECK
                content = (STATIC_DIR / "article.html").read_text(encoding="utf-8").replace("</body>", script + "</body>")
                return self.send(content, "text/html; charset=utf-8")
            if route.startswith("/static/"):
                path = STATIC_DIR / route.removeprefix("/static/")
                kind = "text/css" if path.suffix == ".css" else "text/javascript"
                return self.send(path.read_bytes(), kind)
            if route == "/api/classics" and "summary=1" in urlparse(self.path).query:
                return self.send(json.dumps(summaries, ensure_ascii=False), "application/json")
            if route.startswith("/api/classics/") and route.endswith("/chapters"):
                book_id = route.split("/")[3]
                chapters = next(book["chapters"] for book in books if book["id"] == book_id)
                return self.send(json.dumps(chapters, ensure_ascii=False), "application/json")
            responses = {
                "/api/settings": {"engine": "api", "model": "test"},
                "/api/periodicals": {"categories": ["消费与环境", "科技与生活"], "periodicals": periodicals, "total": 3, "syncing": False},
                "/api/classics": books,
                "/api/reading": [
                    {"id": "a111111111111", "title": "Generated article", "section": "custom", "ai": True, "wordCount": 10,
                     "sentenceCount": 1, "created": 100, "preview": "", "translator": "local"},
                    {"id": "a222222222222", "title": "Built in", "section": "periodical"},
                ],
                "/api/reading/a000000000001": article,
                "/api/wordbook/ids": [],
                "/api/known": [],
                "/api/study/stats": {"today": {}},
                "/api/learning/profile": {"track": "cet6", "level": "L2"},
                "/api/asr": {"selected": "small"},
            }
            return self.send(json.dumps(responses.get(route, {}), ensure_ascii=False), "application/json")

        def do_POST(self):
            route = urlparse(self.path).path
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            calls.append((route, body))
            result = {"error": "test next chapter"} if route == "/api/classics/open" else {"ok": True}
            self.send(json.dumps(result), "application/json", 404 if "error" in result else 200)

        def send(self, value, content_type, status=200):
            payload = value.encode("utf-8") if isinstance(value, str) else value
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        command = [
            CHROME, "--headless", "--disable-gpu", "--no-sandbox", "--disable-extensions",
            f"--user-data-dir={tmp_path / 'chrome-profile'}", f"--window-size={width},900",
            "--virtual-time-budget=5000", "--dump-dom", f"http://127.0.0.1:{server.server_port}/reading?retain=yes",
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
        outputs = re.findall(r'<output id="library-test">([^<]+)</output>', result.stdout)
        assert outputs and outputs[-1] == "PASS", outputs[-1] if outputs else result.stderr[-1500:]
        assert "/api/periodicals" in get_routes and "/api/graded" not in get_routes
        assert ("/api/classics/open", {"bookId": first["id"], "chapterIndex": 2}) in calls
        assert ("/api/classics/open", {"bookId": "book-next", "chapterIndex": 2}) in calls
        if width == 1440:
            command[-1] = f"http://127.0.0.1:{server.server_port}/reading/a000000000001"
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
            assert '<output id="library-test">PASS</output>' in result.stdout, result.stdout[-3500:] + result.stderr[-1500:]
            assert ("/api/reading/a000000000001/progress", {"completed": True}) in calls
            command[-1] += "?scroll=yes"
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
            assert '<output id="library-test">PASS</output>' in result.stdout, result.stdout[-3500:] + result.stderr[-1500:]
            command[-1] = f"http://127.0.0.1:{server.server_port}/reading?book=book-next&keep=yes&deep=yes"
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
            assert '<output id="library-test">PASS</output>' in result.stdout, result.stdout[-3500:] + result.stderr[-1500:]
        assert not any(route.startswith("/api/graded") for route, _ in calls)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
