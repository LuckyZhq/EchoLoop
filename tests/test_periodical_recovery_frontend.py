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
<output id="recovery-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#recovery-test");
  const check = (value, message) => { if (!value) throw new Error(message); };
  const waitFor = async condition => {
    for (let i = 0; i < 120 && !condition(); i++) await new Promise(resolve => setTimeout(resolve, 50));
    check(condition(), "timed out");
  };
  try {
    const params = new URLSearchParams(location.search);
    const action = params.get("action");
    const fail = params.get("fail") === "1";
    await waitFor(() => document.querySelector("#manualRecovery"));
    const text = document.querySelector("#manualText");
    const button = action === "retry" ? document.querySelector("#retryFetchBtn") : document.querySelector("#manualRecovery button");
    if (action === "manual") {
      text.value = "An original article body.";
      document.querySelector("#manualRecovery").requestSubmit();
    } else button.click();
    const endpoint = `/api/periodicals/a000000000001/${action === "manual" ? "manual_content" : "retry"}`;
    await waitFor(() => window.articleRequests.some(request => request.url === endpoint));
    const request = window.articleRequests.find(item => item.url === endpoint);
    check(request.method === "POST", "request method");
    if (action === "manual") check(request.body.content === "An original article body.", "manual content");
    check(!window.articleRequests.some(item => item.method === "POST" && ["/api/reading", "/api/periodicals/a000000000001/fetch"].includes(item.url)), "legacy request");
    if (fail) {
      await waitFor(() => !button.disabled);
      check(document.querySelector("#manualRecovery"), "failure form");
      if (action === "manual") check(text.value === "An original article body.", "preserve text");
      check(document.body.textContent.includes("测试失败"), "failure message");
    } else {
      await waitFor(() => document.querySelector("#s0"));
      check(document.querySelector("#body").textContent.includes("An original article body."), "raw content");
      check(document.querySelector("#enrichmentStatus").textContent.includes("正在准备"), "enrichment status");
      check(location.pathname === "/reading/a000000000001", "original article");
    }
    check(!window.articleErrors.length, window.articleErrors.join("; "));
    output.textContent = "PASS";
  } catch (error) { output.textContent = "FAIL: " + error.message; }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Chromium is not installed")
@pytest.mark.parametrize("action,fail,width", [
    ("retry", False, 1440), ("manual", False, 500),
    ("retry", True, 500), ("manual", True, 1440),
])
def test_periodical_recovery(tmp_path, action, fail, width):
    state = {"ready": False}
    stub = {"id": "a000000000001", "title": "Periodical", "section": "periodical",
            "contentCached": False, "content_status": "failed", "error_reason": "timeout"}
    ready = {**stub, "contentCached": True, "content_status": "raw_ready",
             "paragraphs": ["An original article body."]}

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
            if route == "/reading/a000000000001":
                html = (STATIC / "article.html").read_text(encoding="utf-8")
                self.respond(html.replace("</head>", PREPARE + "</head>").replace("</body>", CHECK + "</body>").encode(), "text/html; charset=utf-8")
            elif route.startswith("/static/"):
                self.respond((STATIC / route.removeprefix("/static/")).read_bytes(), "text/css" if route.endswith(".css") else "text/javascript")
            elif route == "/api/reading/a000000000001":
                self.respond(ready if state["ready"] else stub)
            elif route in ("/api/vocab", "/api/sentences"):
                self.respond([])
            elif route == "/api/sidebar":
                self.respond({"recent": []})
            elif route == "/api/language":
                self.respond({"native": "zh-CN", "nativeOptions": {}})
            else:
                self.respond({})

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if fail:
                self.respond({"error": "测试失败"}, status=502)
            else:
                state["ready"] = True
                self.respond(ready)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/reading/a000000000001?action={action}&fail={int(fail)}"
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'chrome-profile'}", f"--window-size={width},900",
            "--virtual-time-budget=10000", "--dump-dom", url,
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35, check=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    match = re.search(r'<output id="recovery-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr
