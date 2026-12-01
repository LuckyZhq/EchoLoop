import json
import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from echoloop import i18n, reading, server
from echoloop.pipeline import Job

STATIC = Path(__file__).resolve().parents[1] / "src" / "echoloop" / "static"
CHROME = next((path for path in (
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
    str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
) if path and Path(path).is_file()), None)


PREPARE = """
<script>
window.pageErrors = [];
window.csRequests = [];
window.csSettingsWrites = [];
window.addEventListener("error", event => window.pageErrors.push(event.message));
window.addEventListener("unhandledrejection", event => window.pageErrors.push(String(event.reason?.stack || event.reason)));
window.streams = [];
const doneJob = {id:"job", stage:"done", stageIndex:4, stageLabel:"完成", percent:100,
  log:[], videoId:"demo", result:{before:1000000, after:500000}, translationFallbackReason:"test"};
class TestEventSource {
  constructor(url) { this.url = url; this.closed = false; window.streams.push(this); }
  addEventListener(name, callback) {
    if (name === "update") setTimeout(() => { if (!this.closed) callback({data:JSON.stringify(doneJob)}); }, 30);
  }
  close() { this.closed = true; }
}
window.EventSource = TestEventSource;
window.fetch = async (url, options = {}) => {
  const path = String(url).split("?")[0];
  let data = {};
  if (path === "/api/language") data = {native:"zh-CN", ui:"zh-CN", nativeOptions:{}, uiOptions:{}};
  else if (path === "/api/sidebar") data = {recent:[], mistakes:0, review:0};
  else if (path === "/api/settings") {
    if (options.method === "POST") window.csSettingsWrites.push(JSON.parse(options.body));
    data = {engine:"local", providers:[], proxy:"", csAccent:"en-GB", csStyle:"natural", csDisplay:"ipa"};
  }
  else if (path === "/api/connected-speech/annotate-batch") {
    const body = JSON.parse(options.body), sentences = body.sentences;
    window.csRequests.push(body);
    const fixtures = __CS_FIXTURE__;
    data = {results: sentences.map(text => fixtures[text])};
  }
  else if (path === "/api/connected-speech/pedagogy") data = __CS_PEDAGOGY__;
  else if (path === "/api/library") data = [{id:"demo", title:"Test video", duration:2, cueCount:1, phraseCount:0}];
  else if (path === "/api/video/demo") data = {id:"demo", title:"Test video", video:"test.mp4",
    cues:[{i:0,start:0,end:1,text:"Hello.",zh:"你好。",marks:[],notes:{}},
          {i:1,start:1,end:2,text:"Goodbye.",zh:"再见。",marks:[],notes:{}}]};
  else if (path === "/api/vocab" || path === "/api/classics") data = [];
  else if (path === "/api/periodicals") data = {categories:[], periodicals:[]};
  else if (path === "/api/reading") data = [{id:"a1", section:"custom", title:"My article", preview:"Hello",
    wordCount:1, sentenceCount:1, created:0}];
  else if (path === "/api/reading/a0123456789ab/highlights") data = [
    {id:"test-hl", cueIndex:0, start:6, end:9, text:"get", color:"yellow", note:"重点"}
  ];
  else if (path === "/api/reading/a0123456789ab") data = {id:"a0123456789ab", section:"custom",
    title:"Test article", content_status:"enriched", images_pending:false,
    cues:[{i:0,p:0,text:"Can I get some coffee?",zh:"能给我咖啡吗？",
      marks:[{s:15,e:21,type:"word",key:"w:coffee"}],
      notes:{"w:coffee":{type:"word",en:"coffee",zh:"咖啡",tags:["六级"]}}}]};
  else if (path === "/api/storage") data = {libraryBytes:1000000, articleBytes:0, videoBytes:1000000,
    videos:[{id:"demo", title:"Test video", height:1080, duration:2, bytes:1000000}]};
  else if (path === "/api/import" || path.endsWith("/shrink")) data = {id:"job", stage:"queued", log:[]};
  else if (path === "/api/tts/status") data = {status:"missing"};
  return new Response(JSON.stringify(data), {headers:{"Content-Type":"application/json"}});
};
</script>
"""

CHECK = """
<output id="module-test">WAITING</output>
<script>
(async () => {
  const result = document.querySelector("#module-test");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const wait = async condition => {
    for (let count = 0; count < 120 && !condition(); count++) await new Promise(resolve => setTimeout(resolve, 25));
    check(condition(), "timed out");
  };
  try {
    const page = document.body.dataset.testPage;
    if (page === "index") {
      await wait(() => document.querySelector("#lib .card"));
      document.querySelector("#url").value = "https://example.com/video";
      document.querySelector("#form").dispatchEvent(new Event("submit", {bubbles:true, cancelable:true}));
      await wait(() => document.querySelector("#job .bar")?.getAttribute("aria-valuenow") === "100");
      check(window.streams.length === 1 && window.streams[0].closed, "import stream");
      check(!document.querySelector("#go").disabled, "import controls");
    } else if (page === "player") {
      await wait(() => document.querySelector("#list .cue"));
      check(document.querySelector("#title").textContent === "Test video", "player title");
      document.body.dispatchEvent(new KeyboardEvent("keydown", {key:"v", bubbles:true}));
      await wait(() => document.querySelector("#capEn .cs-line"));
      check(localStorage.playerConnectedSpeech === "1" && document.querySelector("#cueConnectedSpeech").getAttribute("aria-pressed") === "true", "player connected speech persists");
      const playerWord = document.querySelector("#capEn .cs-word .w[data-w='Hello']");
      check(playerWord?.getAttribute("role") === "button" && playerWord.tabIndex === 0 && document.querySelector("#capEn .k-now"), "player word and karaoke highlight");
      playerWord.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter", bubbles:true, cancelable:true}));
      await wait(() => document.querySelector("#pop")?.textContent.includes("Hello"));
      check(document.querySelector("#capZh").textContent === "你好。", "player keeps sentence translation");
      await wait(() => window.csRequests.some(request => request.sentences.includes("Goodbye.")));
      check(window.csRequests[0].accent === "en-GB" && window.csRequests[0].display_mode === "ipa", "player restores server pronunciation preferences");
      document.body.dispatchEvent(new KeyboardEvent("keydown", {key:"v", bubbles:true}));
      check(!document.querySelector("#capEn .cs-line") && localStorage.playerConnectedSpeech === "0", "player shortcut restores subtitles");
      const before = document.querySelector("#modeBilingual").getAttribute("aria-pressed");
      document.body.dispatchEvent(new KeyboardEvent("keydown", {key:"c", bubbles:true}));
      check(document.querySelector("#modeBilingual").getAttribute("aria-pressed") !== before, "player shortcut");
    } else if (page === "reading") {
      await wait(() => document.querySelector('#tabs [data-tab="mine"]'));
      document.querySelector('#tabs [data-tab="mine"]').click();
      await wait(() => document.querySelector("#list .article-item"));
      check(document.querySelector("#list").textContent.includes("My article"), "reading list");
    } else if (page === "article") {
      await wait(() => document.querySelector("#s0"));
      check(document.querySelector("#title").textContent === "Test article", "article title");
      document.querySelector("#sentenceMode").click();
      check(document.querySelector("#sentenceMode").getAttribute("aria-pressed") === "true", "article mode");
      await wait(() => document.querySelector("#s0 mark.word") && document.querySelector("#s0 mark.user-hl"));
      document.querySelector("#csModeBtn").click();
      await wait(() => document.querySelector("#s0 .cs-line"));
      const line = document.querySelector("#s0 .cs-line");
      const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT, {
        acceptNode: node => node.parentElement?.closest(".cs-ipa") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
      });
      let originalText = "", textNode;
      while ((textNode = walker.nextNode())) originalText += textNode.nodeValue;
      check(originalText === "Can I get some coffee?", "article preserves original text and spaces");
      check(line.querySelector("mark.word[data-key='w:coffee']"), "article keeps the existing vocabulary mark");
      check(line.querySelector("mark.user-hl"), "article keeps the user's highlight");
      const word = line.querySelector(".cs-word .w[data-w='get']");
      const blue = line.querySelector(".cs-unreleased[role='button']");
      check(word?.getAttribute("role") === "button" && blue && !blue.closest(".cs-word").hasAttribute("role"), "lookup and blue stop have separate focus targets");
      const root = document.documentElement, articlePage = document.querySelector(".article-page");
      const previousTheme = root.dataset.theme, previousPalette = root.dataset.eyecarePalette, previousEyeCare = articlePage.dataset.eyecare;
      for (const theme of ["light", "dark"]) {
        root.dataset.theme = theme;
        articlePage.dataset.eyecare = "1";
        for (const palette of ["parchment", "sage", "sepia", "gray"]) {
          root.dataset.eyecarePalette = palette;
          check(getComputedStyle(blue).backgroundColor !== "rgba(0, 0, 0, 0)", `${theme}/${palette} blue stop visible`);
          check(getComputedStyle(line.querySelector(".cs-ipa")).color !== getComputedStyle(document.querySelector(".article-paper")).backgroundColor,
            `${theme}/${palette} pronunciation visible`);
        }
      }
      if (previousTheme === undefined) delete root.dataset.theme; else root.dataset.theme = previousTheme;
      if (previousPalette === undefined) delete root.dataset.eyecarePalette; else root.dataset.eyecarePalette = previousPalette;
      if (previousEyeCare === undefined) delete articlePage.dataset.eyecare; else articlePage.dataset.eyecare = previousEyeCare;
      blue.focus();
      blue.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter", bubbles:true, cancelable:true}));
      await wait(() => document.querySelector(".cs-popover"));
      check(document.querySelector(".cs-popover").textContent.includes("失去爆破"), "blue stop explanation");
      check(document.activeElement === document.querySelector(".cs-popover"), "explanation receives keyboard focus");
      document.dispatchEvent(new KeyboardEvent("keydown", {key:"Escape", bubbles:true}));
      check(document.activeElement === blue, "closing explanation restores focus");
      document.querySelector("#csModeBtn").click();
      check(!document.querySelector("#s0 .cs-line") && document.querySelector("#s0 mark.word"), "article restores marks");
    } else {
      await wait(() => document.querySelector("#csAccent")?.options.length > 0);
      for (const [key, value] of [["csAccent", "en-GB"], ["csStyle", "casual"], ["csDisplay", "ipa"]]) {
        const select = document.getElementById(key);
        select.value = value;
        select.dispatchEvent(new Event("change", {bubbles:true}));
        check(localStorage.getItem(key) === value, `${key} saved locally`);
      }
      await wait(() => window.csSettingsWrites.length >= 3);
      const saved = window.csSettingsWrites.at(-1);
      check(saved.csAccent === "en-GB" && saved.csStyle === "casual" && saved.csDisplay === "ipa", "connected speech preferences synced");
      await wait(() => document.querySelector('[data-shrink="720"]'));
      window.confirmDialog = async () => true;
      document.querySelector('[data-shrink="720"]').click();
      await wait(() => window.streams.length && window.streams[0].closed);
      check(window.streams[0].url === "/api/jobs/job/stream", "shrink stream");
    }
    check(!window.pageErrors.length, window.pageErrors.join("; "));
    result.textContent = "PASS";
  } catch (error) { result.textContent = "FAIL: " + (error.stack || error.message); }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
@pytest.mark.parametrize("page,path", [
    ("index", "/listening"),
    ("player", "/player/demo"),
    ("reading", "/reading?tab=periodical"),
    ("article", "/reading/a0123456789ab"),
    ("settings", "/settings/data"),
])
def test_extracted_pages_run_without_globals_errors(tmp_path, page, path):
    fixtures, teaching = {}, {}
    if page in ("player", "article"):
        from echoloop.connected_speech.pedagogy_zh import pedagogy
        from echoloop.connected_speech.predictor import annotate
        fixtures = {text: annotate(text) for text in ("Hello.", "Goodbye.", "Can I get some coffee?")}
        teaching = pedagogy()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                if not file.is_file():
                    self.send_error(404)
                    return
                body = file.read_bytes()
                content_type = "text/css" if file.suffix == ".css" else "application/javascript"
            else:
                source = (STATIC / f"{page}.html").read_text(encoding="utf-8")
                prepare = PREPARE.replace("__CS_FIXTURE__", json.dumps(fixtures, ensure_ascii=False))
                prepare = prepare.replace("__CS_PEDAGOGY__", json.dumps(teaching, ensure_ascii=False))
                source = source.replace("</head>", prepare + "</head>")
                source = re.sub(r"<body(?=[\s>])", f'<body data-test-page="{page}"', source, count=1)
                body = source.replace("</body>", CHECK + "</body>").encode()
                content_type = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'profile'}", "--virtual-time-budget=6000", "--dump-dom",
            f"http://127.0.0.1:{httpd.server_port}{path}",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
    match = re.search(r'<output id="module-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_real_browser_receives_streams_and_falls_back_on_404(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "load", lambda *_: {"ui": "zh-CN", "zh": "zh-CN"})
    article = {"id": "a0123456789ab", "content_status": "enriched", "images_pending": False}
    monkeypatch.setattr(reading, "load_article", lambda aid: article if aid == article["id"] else None)
    job = Job(url="sample", stage="done")
    app = SimpleNamespace(dic=None, pipeline=SimpleNamespace(jobs={job.id: job}))
    document = f"""
<output id="stream-test">WAITING</output>
<script>
async function api(path) {{
  const response = await fetch(path), data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error), {{status: response.status}});
  return data;
}}
</script>
<script type="module">
import {{subscribeJob, subscribeReadingEnrichment}} from "/static/js/shared/jobs.js";
const complete = new Set(), result = document.querySelector("#stream-test");
function done(name) {{ complete.add(name); if (complete.size === 3) result.textContent = "PASS"; }}
subscribeJob("{job.id}", {{onDone: job => {{ if (job.stage === "done") done("job"); }}}});
subscribeReadingEnrichment("{article['id']}", {{onSettled: value => {{
  if (value.content_status === "enriched" && !value.images_pending) done("article");
}}}});
subscribeJob("missing", {{onError: error => {{ if (error.status === 404 && error.terminal) done("missing"); }}}});
</script>
""".encode()

    class Handler(server.make_handler(app)):
        def do_GET(self):
            if urlsplit(self.path).path != "/sse-test":
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(document)))
            self.end_headers()
            self.wfile.write(document)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'profile'}", "--virtual-time-budget=6000", "--dump-dom",
            f"http://127.0.0.1:{httpd.server_port}/sse-test",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
    assert '<output id="stream-test">PASS</output>' in result.stdout
