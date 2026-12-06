import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_article_reading import CHROME, PREPARE, STATIC


CHECK = """
<output id="phase-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#phase-test");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const waitFor = async condition => {
    for (let tries = 0; tries < 200 && !condition(); tries++) await new Promise(resolve => setTimeout(resolve, 50));
    check(condition(), "timed out");
  };
  try {
    await waitFor(() => document.querySelector("#s0"));
    check(document.querySelector("#s0").textContent.includes("curious"), "raw text");
    check(document.querySelector("#enrichmentStatus").textContent.includes("正在准备"), "raw status");
    await waitFor(() => document.querySelector("#chapterDrawerBtn") && !document.querySelector("#chapterDrawerBtn").hidden);
    document.querySelector("#chapterDrawerBtn").click();
    check(document.querySelector("#chapterDrawer").open, "chapter drawer");
    check(document.querySelector("#chapterDrawer [aria-current=page]"), "current chapter");
    document.querySelector("#chapterDrawer [data-close-drawer]").click();
    document.querySelector("#sentenceMode").click();
    check(document.querySelector("#sentenceMode").getAttribute("aria-pressed") === "true", "sentence mode");
    document.querySelector("#bilingualMode").click();
    await waitFor(() => document.querySelector("#enrichmentStatus").textContent.includes("已更新"));
    check(document.querySelector("#body").textContent.includes("好奇"), "enriched translation");
    document.querySelector("#articleSummary").scrollIntoView();
    await waitFor(() => document.querySelector("[data-summary-save]"));
    document.querySelector("[data-summary-save]").click();
    await waitFor(() => document.querySelector("#summaryContent").textContent.includes("已收藏 1 个生词"));
    const save = window.articleRequests.find(request => request.url === "/api/vocab" && request.method === "POST");
    check(save && save.body.articleId === "phase-unit" && save.body.sentenceIndex === 0, "word source");
    document.querySelector("#summaryComplete").click();
    await waitFor(() => window.articleRequests.some(request => request.body?.completed_chapter === 1));
    check(document.querySelector("#summaryVocab").getAttribute("href") === "/vocab?article=phase-unit", "vocab link");
    check(!window.articleErrors.length, window.articleErrors.join("; "));
    output.textContent = "PASS";
  } catch (error) { output.textContent = "FAIL: " + (error.stack || error.message); }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Chromium is not installed")
@pytest.mark.parametrize("width", [1440, 500])
def test_progressive_reading_summary_and_drawers(tmp_path, width):
    state = {"requests": 0, "saved": False}
    cue = {"i": 0, "p": 0, "text": "A curious reader continues.", "zh": "一位好奇的读者继续阅读。",
           "marks": [], "notes": {"w:curious": {"type": "word", "en": "curious", "zh": "好奇的", "rank": 500}}}
    base = {"id": "phase-unit", "title": "A chapter", "section": "classic", "bookId": "book-one", "chapterIndex": 1}

    class Handler(BaseHTTPRequestHandler):
        def respond(self, data, content_type="application/json"):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/reading/phase-unit":
                page = (STATIC / "article.html").read_text(encoding="utf-8")
                self.respond(page.replace("</head>", PREPARE + "</head>").replace("</body>", CHECK + "</body>").encode(), "text/html; charset=utf-8")
            elif route.startswith("/static/"):
                self.respond((STATIC / route.removeprefix("/static/")).read_bytes(), "text/css" if route.endswith(".css") else "text/javascript")
            elif route == "/api/reading/phase-unit":
                state["requests"] += 1
                self.respond({**base, **({"content_status": "raw_ready", "paragraphs": [cue["text"]]}
                                       if state["requests"] == 1 else {"content_status": "enriched", "cues": [cue]})})
            elif route == "/api/reading/phase-unit/summary":
                self.respond({"saved_words": [{"en": "curious"}] if state["saved"] else [],
                              "saved_word_count": int(state["saved"]), "saved_sentence_count": 0,
                              "recommended_words": [] if state["saved"] else [{**cue["notes"]["w:curious"], "sentenceIndex": 0}]})
            elif route == "/api/classics/book-one/chapters":
                self.respond([{"chapterIndex": 1, "title": "Chapter one", "articleId": "phase-unit", "completedAt": 0}])
            elif route == "/api/classics/book-one/progress":
                self.respond({"last_chapter_index": 1, "last_sentence_index": 0, "completed_chapters": []})
            elif route in ("/api/vocab", "/api/sentences"):
                self.respond([])
            elif route == "/api/language":
                self.respond({"native": "zh-CN", "nativeOptions": {}})
            elif route == "/api/sidebar":
                self.respond({"recent": []})
            else:
                self.respond({})

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if urlsplit(self.path).path == "/api/vocab":
                state["saved"] = True
            self.respond({})

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'chrome-profile'}", f"--window-size={width},900",
            "--virtual-time-budget=16000", "--dump-dom",
            f"http://127.0.0.1:{server.server_port}/reading/phase-unit?theme=light",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35, check=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    match = re.search(r'<output id="phase-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr
