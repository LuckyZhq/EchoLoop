import json
import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest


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
localStorage.setItem("appearance", new URLSearchParams(location.search).get("theme"));
localStorage.setItem("readingZh", "0");
localStorage.setItem("ttsEngine", "system");
localStorage.setItem("textSize", "1");
localStorage.setItem("lessonEngine", "local");
window.articleErrors = [];
window.spoken = [];
window.audioPlays = [];
window.articleRequests = [];
window.pendingLessons = [];
window.pendingTts = [];
window.holdLessons = false;
window.holdTts = false;
Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
  getVoices: () => [],
  cancel: () => {},
  speak: utterance => window.spoken.push(utterance)
}});
window.Audio = class {
  pause() {}
  play() { window.audioPlays.push(this.src); return Promise.resolve(); }
};
const originalFetch = window.fetch.bind(window);
window.fetch = (url, options = {}) => {
  if (String(url).startsWith("/api/"))
    window.articleRequests.push({ url: String(url), method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null });
  if (url === "/api/sentence/analyze" && window.holdLessons)
    return new Promise(resolve => window.pendingLessons.push({ resolve, body: JSON.parse(options.body) }));
  if (url === "/api/tts/status" && window.holdTts)
    return new Promise(resolve => window.pendingTts.push(resolve));
  return originalFetch(url, options);
};
window.addEventListener("error", event => window.articleErrors.push(event.error?.stack || event.message));
window.addEventListener("unhandledrejection", event => window.articleErrors.push(event.reason?.stack || String(event.reason)));
</script>
"""

CHECK = """
<output id="article-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#article-test");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const waitFor = async condition => {
    for (let tries = 0; tries < 80 && !condition(); tries++)
      await new Promise(resolve => setTimeout(resolve, 50));
    check(condition(), "timed out");
  };
  try {
    await waitFor(() => document.querySelector("#s1"));
    check(document.querySelector("#s0") && document.querySelector("#s1"), "sentences did not load");
    check(document.body.classList.contains("article-page"), "page scope");
    check(document.documentElement.dataset.theme === new URLSearchParams(location.search).get("theme"), "theme");
    check(document.documentElement.scrollWidth <= window.innerWidth + 1, "horizontal overflow");
    check(document.querySelector("#meta").textContent.includes("分钟"), "article metadata");
    check(document.querySelector("#s0 mark.phrase") && document.querySelector("#s0 mark.word"), "highlight marks");
    const phraseStyle = getComputedStyle(document.querySelector("#s0 mark.phrase"));
    const wordStyle = getComputedStyle(document.querySelector("#s0 mark.word"));
    check(phraseStyle.backgroundColor === "rgba(0, 0, 0, 0)" && phraseStyle.textDecorationStyle === "dashed",
      "phrase underline");
    check(wordStyle.backgroundColor !== "rgba(0, 0, 0, 0)", "word highlight");
    document.querySelector("#s0").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    check(document.querySelector("#sentToolbar").getBoundingClientRect().top
      >= document.querySelector(".article-tools").getBoundingClientRect().bottom, "sentence toolbar overlaps page controls");
    document.querySelector("#body").style.maxWidth = "190px";
    document.querySelector("#s1").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    const bar = document.querySelector("#sentToolbar").getBoundingClientRect();
    const overlaps = box => bar.left < box.right && bar.right > box.left && bar.top < box.bottom && bar.bottom > box.top;
    check(![...document.querySelectorAll("#body .sent-en")].some(element => [...element.getClientRects()].some(overlaps)),
      "sentence toolbar overlaps article text");
    document.querySelector("#s0").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    document.querySelector("#sentToolbar").dispatchEvent(new PointerEvent("pointerenter", { pointerType: "mouse" }));
    await new Promise(resolve => setTimeout(resolve, 180));
    check(document.querySelector("#sentSave").dataset.saveSent === "1", "toolbar target changed on approach");
    document.querySelector("#body").style.maxWidth = "";
    document.querySelector("#s0").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    await new Promise(resolve => setTimeout(resolve, 180));
    const toolBoxes = [".article-segment", "#marksBtn", ".article-size", "#eyeCareBtn", "#readBtn", "#panelBtn", "#moreBtn"]
      .map(sel => document.querySelector(sel).getBoundingClientRect());
    check(toolBoxes.every(box => Math.abs(box.height - 34) <= 1), "article toolbar controls share unified 34px height");
    if (window.innerWidth > 700) {
      check(toolBoxes.every(box => Math.abs(box.top - toolBoxes[0].top) <= 1), "article toolbar controls align on desktop");
    }
    const eyeCareBtn = document.querySelector("#eyeCareBtn");
    check(eyeCareBtn.getAttribute("aria-pressed") === "false" && !document.body.dataset.eyecare, "eye care defaults off");
    eyeCareBtn.click();
    check(eyeCareBtn.getAttribute("aria-pressed") === "true" && document.body.dataset.eyecare === "1", "eye care turns on");
    check(localStorage.readingEyeCare === "1", "eye care persists to localStorage");
    const theme = new URLSearchParams(location.search).get("theme");
    const paperBg = getComputedStyle(document.querySelector(".article-paper")).backgroundColor;
    check(paperBg === (theme === "light" ? "rgb(247, 241, 225)" : "rgb(39, 35, 29)"), "eye care paper background matches theme");
    eyeCareBtn.click();
    check(eyeCareBtn.getAttribute("aria-pressed") === "false" && !document.body.dataset.eyecare, "eye care turns off");
    check(localStorage.readingEyeCare === "0", "eye care off persists to localStorage");
    if (window.innerWidth <= 1280) {
      check(document.querySelector("#companion").hidden, "compact companion initially closed");
      document.querySelector("#panelBtn").click();
      check(document.activeElement.id === "tabLesson", "panel opens with focus");
      document.querySelector("#panelClose").focus();
      document.querySelector("#panelClose").dispatchEvent(new KeyboardEvent("keydown", {
        key: "Tab", bubbles: true, cancelable: true
      }));
      check(document.activeElement.id === "tabLesson", "panel traps keyboard focus");
      document.querySelector("#panelClose").click();
      check(document.activeElement.id === "panelBtn", "panel close restores focus");
    }
    check(Number(localStorage.textSize) === 1, "initial text size");
    document.querySelector("#sizeUp").click();
    check(Math.abs(Number(localStorage.textSize) - 1.1) < 0.001, "increase text size");
    check(Math.abs(parseFloat(document.documentElement.style.getPropertyValue("--text-scale")) - 1.1) < 0.001,
      "text scale");
    document.querySelector("#sizeDown").click();
    check(Number(localStorage.textSize) === 1, "decrease text size");

    document.querySelector("#readBtn").click();
    await waitFor(() => window.spoken.length === 1);
    check(window.spoken[0].text === "She picked up a curious stone.", "system speech starts at first sentence");
    window.spoken[0].onend();
    await waitFor(() => window.spoken.length === 2);
    check(window.spoken[1].text === "Another stone stayed nearby.", "system speech advances");
    document.querySelector("#readBtn").click();
    const spokenCount = window.spoken.length;
    window.spoken[1].onend?.();
    check(window.spoken.length === spokenCount, "stopped system speech advances");

    document.querySelector("#s1").focus();
    document.querySelector("#readBtn").click();
    await waitFor(() => window.spoken.length === spokenCount + 1);
    check(window.spoken.at(-1).text === "Another stone stayed nearby.", "speech starts at selected sentence");
    document.querySelector("#readBtn").click();
    document.querySelector("#s0").focus();
    localStorage.setItem("ttsEngine", "neural");
    document.querySelector("#readBtn").click();
    await waitFor(() => window.audioPlays.length === 1);
    const firstAudio = new URL(window.audioPlays[0], location.origin);
    check(firstAudio.pathname === "/api/tts" && firstAudio.searchParams.get("speed") === "0.95", "neural speech URL");
    check(firstAudio.searchParams.get("text") === "She picked up a curious stone.", "neural speech starts");
    ttsAudio.onended();
    await waitFor(() => window.audioPlays.length === 2);
    check(new URL(window.audioPlays[1], location.origin).searchParams.get("text") === "Another stone stayed nearby.",
      "neural speech advances");
    document.querySelector("#readBtn").click();

    ttsState = null;
    ttsCheckedAt = 0;
    window.holdTts = true;
    document.querySelector("#readBtn").click();
    await waitFor(() => window.pendingTts.length === 1);
    document.querySelector("#readBtn").click();
    window.pendingTts.shift()(new Response('{"status":"ready"}', { headers: { "Content-Type": "application/json" } }));
    await new Promise(resolve => setTimeout(resolve, 50));
    check(window.audioPlays.length === 2, "stopped pending neural speech starts");
    window.holdTts = false;

    document.querySelector("#s0").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    document.querySelector("#sentTranslate").click();
    check(!document.querySelector("#s0 .article-sent-translation").hidden, "single sentence translation");
    document.querySelector("#sentSave").click();
    await waitFor(() => document.querySelector("#s0.article-saved-sent"));
    check(!document.querySelector("#s0 .article-saved-star"), "saved sentence uses underline without star icon");
    check(getComputedStyle(document.querySelector("#s0 .sent-en")).textDecorationLine.includes("underline"),
      "saved sentence underline visible");
    document.querySelector("#sentSave").click();
    await waitFor(() => !document.querySelector("#s0.article-saved-sent"));
    document.querySelector("#sentAnalyze").click();
    await waitFor(() => document.querySelector("[data-lesson-word]"));
    const request = window.articleRequests.find(item => item.url === "/api/sentence/analyze");
    check(request?.body.articleId === "a0123456789ab" && request.body.index === 0
      && request.body.engine === "local" && request.body.text === "She picked up a curious stone.", "lesson request");
    localStorage.setItem("ttsEngine", "system");
    const beforeInterruption = window.spoken.length;
    document.querySelector("#readBtn").click();
    await waitFor(() => window.spoken.length === beforeInterruption + 1);
    const oldOnEnd = window.spoken.at(-1).onend;
    document.querySelector("[data-lesson-word]").click();
    await waitFor(() => document.querySelector("#pop.show [data-save]"));
    document.querySelector("#pop [data-speak]").click();
    await waitFor(() => window.spoken.length === beforeInterruption + 2);
    const afterWordSpeech = window.spoken.length;
    oldOnEnd?.();
    check(window.spoken.length === afterWordSpeech, "word pronunciation stops continuous speech");
    document.querySelector("#pop [data-save]").click();
    await waitFor(() => window.articleRequests.some(item => item.url === "/api/vocab" && item.method === "POST"));
    const saved = window.articleRequests.find(item => item.url === "/api/vocab" && item.method === "POST");
    check(JSON.stringify(saved.body.spans) === "[[16,23]]", "saved word spans");
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    check(!document.querySelector("#pop").classList.contains("show"), "escape closes word card");
    document.querySelector('#lessonPanel [data-save="p:picked up"]').click();
    await waitFor(() => window.articleRequests.filter(item => item.url === "/api/vocab" && item.method === "POST").length === 2);
    const phrase = window.articleRequests.filter(item => item.url === "/api/vocab" && item.method === "POST")[1];
    check(JSON.stringify(phrase.body.spans) === "[[4,13]]", "saved phrase spans");
    document.querySelector("#lessonRefresh").click();
    await waitFor(() => window.articleRequests.filter(item => item.url === "/api/sentence/analyze").length === 2);
    check(window.articleRequests.filter(item => item.url === "/api/sentence/analyze")[1].body.force === true,
      "force lesson refresh");
    document.querySelector("#tabFocus").click();
    check(!document.querySelector("#focusPanel").hidden && document.querySelector("[data-focus-cue]"),
      "article vocabulary list");
    document.querySelector("[data-focus-cue]").click();
    check(location.hash === "#s0" && document.querySelector("#s0").classList.contains("flash"), "locate source sentence");
    const shortcutTarget = document.querySelector("#sizeUp");
    shortcutTarget.focus();
    shortcutTarget.dispatchEvent(new KeyboardEvent("keydown", { key: "c", bubbles: true }));
    check(localStorage.readingZh === "1", "C toggles bilingual mode");
    check([...document.querySelectorAll("#s0 .sent-zh, #s0 .article-sent-translation")]
      .filter(element => element.getClientRects().length).length === 1, "duplicate sentence translation");
    shortcutTarget.dispatchEvent(new KeyboardEvent("keydown", { key: "m", bubbles: true }));
    check(!document.querySelector("#s0 mark"), "M hides annotations");
    document.querySelector("#s1").focus();
    document.querySelector("#s1").dispatchEvent(new KeyboardEvent("keydown", { key: "m", bubbles: true }));
    check(document.activeElement.id === "s1", "sentence focus survives redraw");
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    check(document.activeElement.matches(".w[data-w], mark[data-key]"), "keyboard selects a word");
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    await waitFor(() => document.querySelector("#pop.show"));
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "m", bubbles: true }));
    check(document.activeElement.matches("#s1 .w[data-w], #s1 mark[data-key]"), "word focus survives redraw");

    window.holdLessons = true;
    const lessonEngine = document.querySelector("#lessonEngine");
    lessonEngine.value = "api";
    lessonEngine.dispatchEvent(new Event("change"));
    await waitFor(() => window.pendingLessons.length === 1);
    check(lessonEngine.disabled && document.querySelector("#lessonRefresh").disabled, "lesson controls disabled");
    document.querySelector("#lessonRefresh").click();
    openLesson(0);
    check(window.pendingLessons.length === 1, "refresh starts duplicate request");
    document.querySelector("#s1").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    document.querySelector("#sentAnalyze").click();
    await waitFor(() => window.pendingLessons.length === 2);
    const lessonResponse = text => new Response(JSON.stringify({
      source: "api", cached: false, sentence: text, translation: "",
      structure: [{ segment: text, role: "句子" }], vocabulary: [], expressions: []
    }), { headers: { "Content-Type": "application/json" } });
    window.pendingLessons[1].resolve(lessonResponse("Another stone stayed nearby."));
    await waitFor(() => !document.querySelector("#lessonCards").hasAttribute("aria-busy")
      && document.querySelector("#lessonCards").textContent.includes("Another stone stayed nearby."));
    check(!lessonEngine.disabled && !document.querySelector("#lessonRefresh").disabled, "lesson controls restored");
    window.pendingLessons[0].resolve(lessonResponse("She picked up a curious stone."));
    await new Promise(resolve => setTimeout(resolve, 50));
    check(document.querySelector("#lessonCards").textContent.includes("Another stone stayed nearby."),
      "stale lesson replaced selected sentence");
    document.querySelector("#lessonCards").textContent = "old content";
    loadLesson();
    check(document.querySelector("#lessonCards").textContent.includes("Another stone stayed nearby.")
      && !document.querySelector("#lessonCards").hasAttribute("aria-busy")
      && window.pendingLessons.length === 2, "memory cache did not render immediately");
    document.querySelector("#lessonRefresh").click();
    await waitFor(() => window.pendingLessons.length === 3);
    check(lessonEngine.disabled && document.querySelector("#lessonRefresh").disabled, "refresh controls disabled");
    window.pendingLessons[2].resolve(new Response('{"error":"test failure"}', {
      status: 500, headers: { "Content-Type": "application/json" }
    }));
    await waitFor(() => document.querySelector("#lessonStatus").textContent === "解析失败");
    check(!lessonEngine.disabled && !document.querySelector("#lessonRefresh").disabled, "failed request controls restored");
    openLesson(0);
    await waitFor(() => window.pendingLessons.length === 4);
    openLesson(1);
    check(!lessonEngine.disabled && !document.querySelector("#lessonRefresh").disabled
      && document.querySelector("#lessonCards").textContent.includes("Another stone stayed nearby."),
      "cached selection did not cancel pending state");
    window.pendingLessons[3].resolve(lessonResponse("She picked up a curious stone."));
    await new Promise(resolve => setTimeout(resolve, 50));
    check(document.querySelector("#lessonCards").textContent.includes("Another stone stayed nearby."),
      "stale request replaced cached selection");
    window.holdLessons = false;

    document.querySelector("#s0").dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" }));
    document.querySelector("#readBtn").click();
    await waitFor(() => window.spoken.length === afterWordSpeech + 1);
    const pageLeaveOnEnd = window.spoken.at(-1).onend;
    window.dispatchEvent(new Event("pagehide"));
    pageLeaveOnEnd?.();
    check(window.spoken.length === afterWordSpeech + 1, "page leave stops continuous speech");
    check(window.articleErrors.length === 0, "console error: " + window.articleErrors.join("; "));
    output.textContent = "PASS";
  } catch (error) {
    output.textContent = "FAIL: " + error.message;
  }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Chromium is not installed")
@pytest.mark.parametrize("width", [1440, 1100, 500])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_article_layout_in_browser(tmp_path, width, theme):
    cues = [
        {"i": 0, "text": "She picked up a curious stone.", "zh": "她捡起了一块奇特的石头。",
         "marks": [{"s": 4, "e": 13, "key": "p:pick up", "type": "phrase"},
                   {"s": 16, "e": 23, "key": "w:curious", "type": "word"}],
         "notes": {"p:pick up": {"type": "phrase", "en": "pick up", "zh": "捡起"},
                   "w:curious": {"type": "word", "en": "curious", "zh": "奇特的",
                                 "rank": 5000, "tags": ["六级"]}}},
        {"i": 1, "text": "Another stone stayed nearby.", "zh": "另一块石头留在附近。",
         "marks": [], "notes": {}},
    ]
    payload = {"id": "a0123456789ab", "title": "A Reading Test", "cues": cues,
               "translator": "local", "lang": "zh-CN"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/reading/a0123456789ab":
                page = (STATIC / "article.html").read_text(encoding="utf-8")
                body = page.replace("</head>", PREPARE + "</head>").replace("</body>", CHECK.split("<script>", 1)[0] + "</body>")
                self.respond(body.encode(), "text/html; charset=utf-8")
            elif route.startswith("/static/"):
                content = (STATIC / route.removeprefix("/static/")).read_bytes()
                if route == "/static/js/pages/article.js":
                    content += CHECK.split("<script>", 1)[1].rsplit("</script>", 1)[0].encode()
                self.respond(content, "text/css" if route.endswith(".css") else "text/javascript")
            elif route == "/api/reading/a0123456789ab":
                self.respond(json.dumps(payload).encode(), "application/json")
            elif route in ("/api/vocab", "/api/sentences"):
                self.respond(b"[]", "application/json")
            elif route == "/api/language":
                self.respond(b'{"native":"zh-CN","nativeOptions":{}}', "application/json")
            elif route == "/api/sidebar":
                self.respond(b'{"recent":[]}', "application/json")
            elif route == "/api/tts/status":
                self.respond(b'{"status":"ready"}', "application/json")
            elif route == "/api/lookup":
                self.respond(b'{"en":"curious","zh":"curious","tags":["\\u516d\\u7ea7"]}', "application/json")
            else:
                self.respond(b"{}", "application/json")

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            route = urlsplit(self.path).path
            if route == "/api/sentence/analyze":
                response = {"source": body.get("engine", "local"), "cached": False,
                            "sentence": cues[body["index"]]["text"], "translation": cues[body["index"]]["zh"],
                            "structure": [{"segment": "She", "role": "主语"}],
                            "vocabulary": [{"word": "curious", "meaning": "奇特的", "pos": "adj"}],
                            "expressions": [{"phrase": "picked up", "explanation": "捡起"}]}
            elif route == "/api/sentences":
                response = {"id": "sentence-1"}
            else:
                response = {}
            self.respond(json.dumps(response).encode(), "application/json")

        def do_DELETE(self):
            self.respond(b"{}", "application/json")

        def respond(self, body, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'chrome-profile'}", f"--window-size={width},900",
            "--virtual-time-budget=8000", "--dump-dom",
            f"http://127.0.0.1:{server.server_port}/reading/a0123456789ab?id=a0123456789ab&theme={theme}",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    match = re.search(r'<output id="article-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr


HL_CHECK = """
<output id="hl-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#hl-test");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const waitFor = async (condition, label = "timed out") => {
    for (let tries = 0; tries < 80 && !condition(); tries++)
      await new Promise(resolve => setTimeout(resolve, 40));
    check(condition(), label);
  };
  const selectRange = (startNode, startOffset, endNode, endOffset) => {
    const sel = window.getSelection();
    sel.removeAllRanges();
    const r = document.createRange();
    r.setStart(startNode, startOffset);
    r.setEnd(endNode, endOffset);
    sel.addRange(r);
    const target = startNode.nodeType === 3 ? startNode.parentElement : startNode;
    target.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0 }));
    document.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerType: "mouse" }));
  };
  try {
    await waitFor(() => document.querySelector("#s1"), "wait s1");
    const stage = new URLSearchParams(location.search).get("stage") || "1";
    const marksBtn = document.querySelector("#marksBtn");
    if (stage === "1") {
      check(marksBtn.getAttribute("aria-pressed") === "true" && document.querySelector("#marksBtnState").textContent === "开启",
        "marks button initial state");
      const s0En = document.querySelector("#s0 .sent-en");
      const pickedSpan = s0En.querySelector('mark[data-key="p:pick up"] span[data-k="1"]');
      const curiousSpan = s0En.querySelector('mark[data-key="w:curious"] span[data-k="4"]');
      selectRange(pickedSpan.firstChild, 0, curiousSpan.firstChild, 7);
      await waitFor(() => !document.querySelector("#highlightToolbar").hidden, "open toolbar on selection");
      check(!document.querySelector("#pop").classList.contains("show"), "selection must not trigger word card");

      // Prevent edge paging while selection is active
      document.querySelector(".article-paper").dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 20 }));
      check(document.querySelector("#pageSelect")?.value !== "1", "selection must not trigger edge paging");

      const tbRect = document.querySelector("#highlightToolbar").getBoundingClientRect();
      check(tbRect.left >= 0 && tbRect.right <= window.innerWidth && tbRect.top >= 0 && tbRect.bottom <= window.innerHeight,
        "highlight toolbar fits viewport");

      // Apply yellow highlight
      document.querySelector('#highlightToolbar [data-hl-color="yellow"]').click();
      await waitFor(() => document.querySelectorAll('#s0 mark.user-hl[data-hl-color="yellow"]').length > 0, "apply yellow highlight");
      const hlId = document.querySelector("#s0 mark.user-hl").dataset.hlId;

      // Add note with Enter
      document.querySelector("#hlNoteToggle").click();
      check(!document.querySelector("#hlNoteRow").hidden, "note row opens");
      const noteInput = document.querySelector("#hlNoteInput");
      noteInput.value = "核心短语笔记";
      noteInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      await waitFor(() => document.querySelector(`#s0 mark.user-hl[data-hl-id="${hlId}"][data-has-note="1"]`), "save note with Enter");

      // Recolor across all 5 colors
      for (const color of ["green", "blue", "pink", "purple"]) {
        document.querySelector(`#highlightToolbar [data-hl-color="${color}"]`).click();
        await waitFor(() => document.querySelector(`#s0 mark.user-hl[data-hl-id="${hlId}"][data-hl-color="${color}"]`), `recolor ${color}`);
      }

      // Escape closes toolbar
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      check(document.querySelector("#highlightToolbar").hidden, "escape hides highlight toolbar");

      // Clicking word inside user highlight opens editor when marksOn is true
      document.querySelector(`#s0 mark.user-hl[data-hl-id="${hlId}"]`).click();
      await waitFor(() => !document.querySelector("#highlightToolbar").hidden, "reopen toolbar on highlight click");
      check(document.querySelector('#highlightToolbar [data-hl-color="purple"]').getAttribute("aria-pressed") === "true",
        "existing highlight activates its swatch");
      check(!document.querySelector("#hlNoteRow").hidden && document.querySelector("#hlNoteInput").value === "核心短语笔记",
        "existing highlight displays saved note");
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));

      // Cross-sentence highlight & delete
      const stoneSpan = document.querySelector("#s0 .w[data-w='stone']");
      const anotherSpan = document.querySelector("#s1 .w[data-w='Another']");
      selectRange(stoneSpan.firstChild, 0, anotherSpan.firstChild, 7);
      await waitFor(() => !document.querySelector("#highlightToolbar").hidden, "open toolbar for cross-sentence selection");
      document.querySelector('#highlightToolbar [data-hl-color="green"]').click();
      await waitFor(() => document.querySelector('#s1 mark.user-hl[data-hl-color="green"]'), "apply green cross-sentence highlight");
      document.querySelector("#hlDeleteBtn").click();
      await waitFor(() => !document.querySelector('#s1 mark.user-hl'), "delete cross-sentence highlight");

      // Check companion panel shows remaining highlight & clicking jumps
      document.querySelector("#tabFocus").click();
      check(document.querySelector("#focusList .article-hl-card-note")?.textContent === "核心短语笔记",
        "companion list shows highlight and note");

      // Switch bilingual, scroll mode, font size -> highlight text remains exact
      document.querySelector("#bilingualBtn").click();
      check([...document.querySelectorAll(`#s0 mark.user-hl[data-hl-id="${hlId}"]`)].map(e => e.textContent).join("") === "picked up a curious",
        "highlight survives bilingual mode");
      document.querySelector("#pageModeBtn").click();
      check([...document.querySelectorAll(`#s0 mark.user-hl[data-hl-id="${hlId}"]`)].map(e => e.textContent).join("") === "picked up a curious",
        "highlight survives scroll mode");
      document.querySelector("#sizeUp").click();
      check([...document.querySelectorAll(`#s0 mark.user-hl[data-hl-id="${hlId}"]`)].map(e => e.textContent).join("") === "picked up a curious",
        "highlight survives font resize");

      // Toggle marks OFF -> hides system marks, keeps user highlights, disables selection popup
      marksBtn.click();
      check(marksBtn.getAttribute("aria-pressed") === "false" && document.querySelector("#marksBtnState").textContent === "关闭",
        "marks button toggles off");
      check(localStorage.readingMarks === "0", "marks state persists");
      check(!document.querySelector("#s0 mark.phrase") && !document.querySelector("#s0 mark.word"), "system marks hidden");
      const userHl = document.querySelector(`#s0 mark.user-hl[data-hl-id="${hlId}"]`);
      check(userHl && getComputedStyle(userHl).backgroundColor !== "rgba(0, 0, 0, 0)", "user highlight remains softly visible");
      const s1Word = document.querySelector("#s1 .w[data-w='Another']");
      selectRange(s1Word.firstChild, 0, s1Word.firstChild, 7);
      check(document.querySelector("#highlightToolbar").hidden, "selection disabled when marks off");
      // Real click collapses selection before opening word card
      window.getSelection().removeAllRanges();
      s1Word.click();
      await waitFor(() => document.querySelector("#pop.show"), "word card opens on click when marks off");
    } else {
      // Stage 2 (fresh page load with same backend & profile): verify persistence
      check(marksBtn.getAttribute("aria-pressed") === "false" && document.querySelector("#marksBtnState").textContent === "关闭",
        "marksOff persisted across reload");
      const restored = [...document.querySelectorAll("#s0 mark.user-hl")];
      check(restored.length > 0 && restored.map(e => e.textContent).join("") === "picked up a curious"
        && restored[0].dataset.hlColor === "purple" && restored[0].dataset.hasNote === "1",
        "user highlight persisted across reload");
    }
    check(window.articleErrors.length === 0, "console error: " + window.articleErrors.join("; "));
    output.textContent = "PASS";
  } catch (error) {
    output.textContent = "FAIL: " + error.message;
  }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Chromium is not installed")
def test_article_highlights_in_browser(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from echoloop import reading, server
    from echoloop.annotate import ANNOTATION_VERSION

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    aid = "a0123456789cd"
    reading.save_article({
        "id": aid,
        "title": "Highlight E2E",
        "translator": "local",
        "lang": "zh-CN",
        "annotation": ANNOTATION_VERSION,
        "cues": [
            {"i": 0, "p": 0, "text": "She picked up a curious stone.", "zh": "她捡起了一块奇特的石头。",
             "marks": [{"s": 4, "e": 13, "key": "p:pick up", "type": "phrase"},
                       {"s": 16, "e": 23, "key": "w:curious", "type": "word"}],
             "notes": {"p:pick up": {"type": "phrase", "en": "pick up", "zh": "捡起"},
                       "w:curious": {"type": "word", "en": "curious", "zh": "奇特的", "rank": 5000, "tags": ["六级"]}}},
            {"i": 1, "p": 0, "text": "Another stone stayed nearby.", "zh": "另一块石头留在附近。",
             "marks": [], "notes": {}},
        ],
    })
    stub_dic = SimpleNamespace(
        lookup=lambda w: {"en": w, "zh": "另一个", "phonetic": "", "tags": []},
        word=lambda _w: None,
        base_form=lambda w: w,
        phrase=lambda _k: None,
    )
    base_handler = server.make_handler(SimpleNamespace(dic=stub_dic, pipeline=None))

    class TestHandler(base_handler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == f"/reading/{aid}":
                page = (STATIC / "article.html").read_text(encoding="utf-8")
                prep = PREPARE.replace('localStorage.setItem("textSize", "1");', "")
                body = page.replace("</head>", prep + "</head>").replace("</body>", HL_CHECK.split("<script>", 1)[0] + "</body>")
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if route == "/static/js/pages/article.js":
                data = (STATIC / "js/pages/article.js").read_bytes() + HL_CHECK.split("<script>", 1)[1].rsplit("</script>", 1)[0].encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), TestHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    profile_dir = tmp_path / "chrome-profile"
    try:
        for stage in ("1", "2"):
            result = subprocess.run([
                CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
                f"--user-data-dir={profile_dir}", "--window-size=1440,900",
                "--virtual-time-budget=8000", "--dump-dom",
                f"http://127.0.0.1:{httpd.server_port}/reading/{aid}?theme=light&stage={stage}",
            ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
            match = re.search(r'<output id="hl-test">([^<]+)</output>', result.stdout)
            assert match and match.group(1) == "PASS", f"stage {stage}: {match.group(1) if match else result.stderr}"
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
