import io
import re
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

from echoloop import i18n
from test_module_pages import CHROME, PREPARE, STATIC


SEARCH_MOCK = """
<script>
const originalFetch = window.fetch;
if (new URL(location.href).searchParams.has("dark")) localStorage.setItem("appearance", "dark");
window.searchRequests = [];
window.fetch = async (url, options) => {
  const target = new URL(url, location.href);
  if (target.pathname !== "/api/search") return originalFetch(url, options);
  const query = target.searchParams.get("q");
  const scope = target.searchParams.get("scope");
  window.searchRequests.push({query, scope});
  await new Promise(resolve => setTimeout(resolve, query === "slow" ? 700 : 20));
  if (query === "error") return new Response("error", {status:500});
  const counts = {vocab:3, sentence:2, video:4, article:5};
  const entries = query === "article" ? [
    {type:"article", title:"article", href:"/reading/a0123456789ab#s0"}
  ] : query === "video" ? [
    {type:"video", title:"video", href:"/player/demo?t=2.5"}
  ] : [
    {type:"vocab", title:query + "<img src=x onerror=alert(1)>", subtitle:"learning", status:"learning",
      context:"context " + query + " <svg onload=alert(1)>", href:"/vocab"},
    {type:"vocab", title:"Known", status:"known", href:"/vocab"},
    {type:"vocab", title:"Unseen", status:"unseen", href:"/vocab"},
    {type:"video", title:query + " video", href:"/player/demo?t=2.5"},
    {type:"article", title:"unsafe", href:"javascript:alert(1)"}
  ];
  return new Response(JSON.stringify({query, total:scope === "all" ? 14 : counts[scope], counts, results:entries}),
    {headers:{"Content-Type":"application/json"}});
};
</script>
"""

CHECK = """
<output id="search-test">WAITING</output>
<script>
(async () => {
  const result = document.querySelector("#search-test");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const wait = async condition => {
    for (let count = 0; count < 200 && !condition(); count++) await sleep(20);
    check(condition(), "timed out");
  };
  const type = value => {
    const field = document.querySelector(".search-input");
    field.value = value;
    field.dispatchEvent(new Event("input", {bubbles:true}));
  };
  try {
    const page = document.body.dataset.testPage;
    if (page === "player") await wait(() => document.querySelector("#list .cue"));
    if (page === "article") await wait(() => document.querySelector("#s0"));
    await wait(() => document.querySelector(".search-dialog"));
    if (innerWidth <= 700) {
      const entry = document.querySelector(".workspace-search").getBoundingClientRect();
      check(entry.width > 0 && entry.left >= 0 && entry.right <= innerWidth, "mobile search entry");
    }
    document.dispatchEvent(new KeyboardEvent("keydown", {key:"k", ctrlKey:true, isComposing:true, bubbles:true, cancelable:true}));
    await sleep(20);
    check(!document.querySelector(".search-dialog").open, "IME shortcut ignored");
    document.dispatchEvent(new KeyboardEvent("keydown", {key:"k", ctrlKey:true, bubbles:true, cancelable:true}));
    await wait(() => document.querySelector(".search-dialog").open);
    check(document.activeElement.classList.contains("search-input"), "input focus");
    document.dispatchEvent(new KeyboardEvent("keydown", {key:"k", ctrlKey:true, bubbles:true, cancelable:true}));
    await wait(() => !document.querySelector(".search-dialog").open);
    document.dispatchEvent(new KeyboardEvent("keydown", {key:"k", metaKey:true, bubbles:true, cancelable:true}));
    await wait(() => document.querySelector(".search-dialog").open);
    if (page === "index") {
      type("discarded");
      await sleep(100);
      type("first");
      await wait(() => document.querySelectorAll(".search-result").length === 4);
      check(!window.searchRequests.some(request => request.query === "discarded"), "200ms debounce");
      check(document.querySelector(".search-filter[data-scope=all] .search-count").textContent === "14", "all count");
      check(document.querySelector(".search-filter[data-scope=article] .search-count").textContent === "5", "article count");
      check(document.querySelector(".status-badge.learning").textContent === (document.body.dataset.lang === "en" ? "Learning" : "学习中"), "status translation");
      check(document.querySelector(".status-badge.known") && document.querySelector(".status-badge.unseen"), "vocabulary statuses");
      const box = document.querySelector(".search-dialog").getBoundingClientRect();
      check(box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight, "dialog viewport");
      if (location.search.includes("dark")) check(document.documentElement.dataset.theme === "dark", "dark theme");
      check(document.querySelector(".search-result").textContent.includes("<svg onload=alert(1)>"), "context text");
      check(!document.querySelector(".search-results img, .search-results svg"), "escaped output");
      check(document.querySelector(".search-results mark").textContent === "first", "highlight");
      type("a[b c*d");
      await wait(() => document.querySelector(".search-result-title")?.textContent.startsWith("a[b"));
      check([...document.querySelectorAll(".search-result-title mark")].slice(0, 2).map(mark => mark.textContent).join("|") === "a[b|c*d", "multiword literal highlights");
      type("slow");
      await wait(() => window.searchRequests.some(request => request.query === "slow"));
      type("fast");
      await wait(() => document.querySelector(".search-result-title")?.textContent.startsWith("fast"));
      await sleep(750);
      check(document.querySelector(".search-result-title").textContent.startsWith("fast"), "out of order response");
      document.querySelector(".search-filter[data-scope=video]").click();
      await wait(() => window.searchRequests.some(request => request.query === "fast" && request.scope === "video"));
      await wait(() => document.querySelector(".search-status").textContent.includes("4"));
      check(document.querySelector(".search-filter[data-scope=vocab] .search-count").textContent === "3", "unfiltered counts");
      const input = document.querySelector(".search-input");
      input.dispatchEvent(new KeyboardEvent("keydown", {key:"ArrowDown", bubbles:true, cancelable:true}));
      check(input.getAttribute("aria-activedescendant") === "globalSearchResult0", "keyboard selection");
      input.dispatchEvent(new KeyboardEvent("keydown", {key:"ArrowDown", bubbles:true, cancelable:true}));
      check(input.getAttribute("aria-activedescendant") === "globalSearchResult1", "keyboard next");
      document.addEventListener("click", event => { if (event.target.closest(".search-result")) event.preventDefault(); });
      localStorage.setItem("searchHistory", JSON.stringify(["FAST", "old1", "old2", "old3", "old4", "old5"]));
      input.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter", bubbles:true, cancelable:true}));
      check(!document.querySelector(".search-dialog").open, "close after result");
      check(JSON.stringify(JSON.parse(localStorage.getItem("searchHistory"))) === JSON.stringify(["fast", "old1", "old2", "old3", "old4"]), "five deduplicated history items");
      document.dispatchEvent(new KeyboardEvent("keydown", {key:"k", metaKey:true, bubbles:true, cancelable:true}));
      await wait(() => document.querySelector(".search-dialog").open);
      check(document.querySelector(".search-history-item").textContent === "fast", "history restored");
      check(document.querySelectorAll(".search-history-item").length === 5, "history display limit");
      document.querySelector(".search-history-clear").click();
      check(!localStorage.getItem("searchHistory"), "history cleared");
      type("error");
      await wait(() => document.querySelector(".search-status").textContent.includes(document.body.dataset.lang === "en" ? "failed" : "失败"));
    } else if (page === "article") {
      let changes = 0;
      window.addEventListener("hashchange", () => changes++);
      type("article");
      await wait(() => document.querySelector(".search-result"));
      document.querySelector(".search-result").click();
      check(changes === 1 && document.querySelector("#s0").classList.contains("flash"), "same article anchor");
      check(!document.querySelector(".search-dialog").open, "article dialog closed");
    } else if (page === "player") {
      await wait(() => document.querySelector("#video").readyState >= 1);
      type("video");
      await wait(() => document.querySelector(".search-result"));
      document.querySelector(".search-result").click();
      await sleep(500);
      const video = document.querySelector("#video");
      check(Math.abs(video.currentTime - 2.5) < .05, `video seek: ${video.currentTime}/${video.duration}, seekable ${video.seekable.length}, url ${location.search}`);
      check(location.search === "?t=2.5", "same video URL");
      check(!document.querySelector(".search-dialog").open, "video dialog closed");
    }
    check(!window.pageErrors.length, window.pageErrors.join("; "));
    result.textContent = "PASS";
  } catch (error) { result.textContent = "FAIL: " + (error.stack || error.message); }
})();
</script>
"""


def fixture_html(page, lang, checks=CHECK):
    source = (STATIC / f"{page}.html").read_text(encoding="utf-8")
    if lang == "en":
        source = i18n.to_ui(source, "en")
    source = source.replace("</head>", PREPARE + SEARCH_MOCK + "</head>")
    source = re.sub(r"<body(?=[\s>])", f'<body data-test-page="{page}" data-lang="{lang}"', source, count=1)
    return source.replace("</body>", checks + "</body>").encode()


class Handler(BaseHTTPRequestHandler):
    page = "index"
    lang = "zh-CN"
    checks = CHECK

    def do_GET(self):
        route = urlsplit(self.path).path
        content_range = None
        if route.startswith("/static/"):
            file = STATIC / route.removeprefix("/static/")
            if not file.is_file():
                self.send_error(404)
                return
            body = i18n.page(file, self.lang) if file.suffix == ".js" else file.read_bytes()
            content_type = "text/css" if file.suffix == ".css" else "application/javascript"
        elif route.startswith("/media/"):
            output = io.BytesIO()
            with wave.open(output, "wb") as audio:
                audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                audio.writeframes(b"\0" * 8000 * 8)
            body = output.getvalue()
            content_type = "audio/wav"
            requested_range = self.headers.get("Range", "")
            if requested_range.startswith("bytes="):
                start = int(requested_range.removeprefix("bytes=").split("-", 1)[0] or 0)
                content_range = f"bytes {start}-{len(body) - 1}/{len(body)}"
                body = body[start:]
        else:
            body = fixture_html(self.page, self.lang, self.checks)
            content_type = "text/html"
        self.send_response(206 if content_range else 200)
        if route.startswith("/media/"):
            self.send_header("Accept-Ranges", "bytes")
        if content_range:
            self.send_header("Content-Range", content_range)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
@pytest.mark.parametrize("page,lang,path,viewport", [
    ("index", "zh-CN", "/", "1280,900"),
    ("index", "en", "/", "1280,900"),
    ("index", "zh-CN", "/?dark=1", "375,812"),
    ("article", "zh-CN", "/reading/a0123456789ab#s0", "1280,900"),
    ("player", "zh-CN", "/player/demo", "1280,900"),
])
def test_global_search_in_browser(tmp_path, page, lang, path, viewport):
    handler = type("SearchHandler", (Handler,), {"page": page, "lang": lang})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--window-size={viewport}",
            f"--user-data-dir={tmp_path / 'profile'}", "--virtual-time-budget=12000", "--dump-dom",
            f"http://127.0.0.1:{httpd.server_port}{path}",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
    match = re.search(r'<output id="search-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr
