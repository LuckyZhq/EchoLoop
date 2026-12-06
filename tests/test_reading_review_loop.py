import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_article_reading import CHROME, PREPARE, STATIC


VOCAB_CHECK = """
<output id="loop-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#loop-test");
  const check = (value, message) => { if (!value) throw new Error(message); };
  const waitFor = async condition => {
    for (let i = 0; i < 100 && !condition(); i++) await new Promise(resolve => setTimeout(resolve, 50));
    check(condition(), "timed out");
  };
  try {
    await waitFor(() => document.querySelector("#count").textContent);
    check(document.querySelector("#count").textContent === "2 个", "article count");
    check(shownItems().every(item => item.articleId === "article-one"), "article filter");
    check(!document.querySelector("#articleFilterNotice").hidden, "filter notice");
    check(document.querySelector("#articleFilterLink").getAttribute("href") === "/reading/article-one", "article link");
    document.querySelector('[data-status="known"]').click();
    check(shownItems().length === 1 && shownItems()[0].en === "known", "status combination");
    document.querySelector('[data-status="all"]').click();
    const source = document.querySelector("#sourceFilter");
    source.value = "video";
    source.dispatchEvent(new Event("change"));
    check(shownItems().length === 0 && document.querySelector("#list").textContent.includes("本篇暂无"), "empty combination");
    source.value = "all";
    source.dispatchEvent(new Event("change"));
    document.querySelector("#clearArticleFilter").click();
    check(shownItems().length === 3 && !new URL(location.href).searchParams.has("article"), "clear filter");
    check(!window.articleErrors.length, window.articleErrors.join("; "));
    output.textContent = "PASS";
  } catch (error) { output.textContent = "FAIL: " + error.message; }
})();
</script>
"""

ARTICLE_CHECK = """
<output id="loop-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#loop-test");
  const check = (value, message) => { if (!value) throw new Error(message); };
  const waitFor = async condition => {
    for (let i = 0; i < 100 && !condition(); i++) await new Promise(resolve => setTimeout(resolve, 50));
    check(condition(), "timed out");
  };
  try {
    await waitFor(() => !document.querySelector("#articleSummary").hidden);
    const button = document.querySelector("#summaryComplete");
    if (!sessionStorage.getItem("checked-completion")) {
      button.click();
      await waitFor(() => document.querySelector("#summaryStatus").textContent.includes("仅此浏览器"));
      check(button.disabled, "completed button");
      check(window.articleRequests.some(request => request.url.endsWith("/progress") && request.body.completed), "progress request");
      check(localStorage.getItem("readingCompleted:a000000000001") === "local", "local persistence");
      sessionStorage.setItem("checked-completion", "1");
      location.reload();
      return;
    }
    check(button.disabled && button.textContent.includes("已标记"), "restored button");
    check(document.querySelector("#summaryStatus").textContent.includes("仅此浏览器"), "restored status");
    check(!window.articleErrors.length, window.articleErrors.join("; "));
    output.textContent = "PASS";
  } catch (error) { output.textContent = "FAIL: " + error.message; }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Chromium is not installed")
@pytest.mark.parametrize("width", [1440, 500])
@pytest.mark.parametrize("page,section", [("vocab", ""), ("article", "periodical"), ("article", "custom")])
def test_reading_review_loop(tmp_path, width, page, section):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, value, content_type="application/json", status=200):
            body = value if isinstance(value, bytes) else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = urlsplit(self.path).path
            if route in ("/vocab", "/reading/a000000000001"):
                filename = "vocab.html" if page == "vocab" else "article.html"
                script = VOCAB_CHECK if page == "vocab" else ARTICLE_CHECK
                preamble = PREPARE.replace("  pause() {}", "  addEventListener() {}\n  pause() {}")
                html = (STATIC / filename).read_text(encoding="utf-8")
                self.respond(html.replace("</head>", preamble + "</head>").replace("</body>", script + "</body>").encode(), "text/html; charset=utf-8")
            elif route.startswith("/static/"):
                self.respond((STATIC / route.removeprefix("/static/")).read_bytes(), "text/css" if route.endswith(".css") else "text/javascript")
            elif route == "/api/vocab":
                self.respond([
                    {"en": "first", "status": "learning", "sources": ["article"], "articleId": "article-one"},
                    {"en": "known", "status": "known", "sources": ["article"], "articleId": "article-one"},
                    {"en": "other", "status": "learning", "sources": ["video"], "articleId": "article-two"},
                ])
            elif route == "/api/reading/a000000000001":
                self.respond({"id": "a000000000001", "title": "Reading", "section": section,
                              "cues": [{"i": 0, "p": 0, "text": "A sentence.", "marks": [], "notes": {}}]})
            elif route == "/api/reading/a000000000001/summary":
                self.respond({"saved_words": [], "saved_word_count": 0, "saved_sentence_count": 0, "recommended_words": []})
            elif route == "/api/sidebar":
                self.respond({"recent": []})
            elif route == "/api/sentences":
                self.respond([])
            elif route == "/api/language":
                self.respond({"native": "zh-CN", "nativeOptions": {}})
            else:
                self.respond({})

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.respond({"error": "not found"}, status=404)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        route = "/vocab?article=article-one" if page == "vocab" else "/reading/a000000000001"
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'chrome-profile'}", f"--window-size={width},900",
            "--virtual-time-budget=12000", "--dump-dom", f"http://127.0.0.1:{server.server_port}{route}",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35, check=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    match = re.search(r'<output id="loop-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr
