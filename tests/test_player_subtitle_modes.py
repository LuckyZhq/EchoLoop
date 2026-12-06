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
localStorage.setItem("zh", location.search.includes("english") ? "0" : "1");
localStorage.setItem("autoPause", "0");
localStorage.setItem("appearance", new URLSearchParams(location.search).get("theme"));
HTMLMediaElement.prototype.play = () => Promise.resolve();
HTMLMediaElement.prototype.pause = () => {};
</script>
"""

CHECK = """
<output id="subtitle-test">WAITING</output>
<script>
(async () => {
  const output = document.querySelector("#subtitle-test");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const button = id => document.querySelector("#" + id);
  const pressed = id => button(id).getAttribute("aria-pressed") === "true";
  const row = index => document.querySelector(`.cue[data-i="${index}"] .zh`);
  const translatedCaption = () => [...document.querySelectorAll("#capEn .ic-zh")].some(
    el => el.textContent.trim() && getComputedStyle(el).visibility !== "hidden");
  const key = value => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: value, bubbles: true}));
  try {
    for (let tries = 0; tries < 80 && document.querySelectorAll("#list .cue").length < 2; tries++)
      await new Promise(resolve => setTimeout(resolve, 50));
    check(document.querySelectorAll("#list .cue").length === 2, "subtitles did not load");
    check(document.documentElement.dataset.theme === new URLSearchParams(location.search).get("theme"), "appearance");
    const initialEnglish = location.search.includes("english");
    check(pressed("modeEnglish") === initialEnglish, "initial preference");
    check(row(0).hidden === initialEnglish && row(1).hidden === initialEnglish, "initial transcript");
    button("modeBilingual").click();
    check(translatedCaption(), "bilingual phrase translation");
    key("p");
    check(document.querySelector("#player").classList.contains("intensive"), "pause shortcut");
    button("modeEnglish").click();
    check(pressed("modeEnglish") && pressed("cueEnglish"), "global English controls");
    check(row(0).hidden && row(1).hidden, "global English transcript");
    check(!translatedCaption() && button("capZh").hidden, "global English caption");
    check(document.querySelector("#notes .note .zh") &&
      getComputedStyle(document.querySelector("#notes .note .zh")).display !== "none", "word notes remain visible");
    check(document.querySelector("#player").classList.contains("intensive"), "global switch changed pause mode");
    button("cueBilingual").click();
    check(pressed("cueBilingual") && pressed("modeEnglish"), "sentence override controls");
    check(!row(0).hidden && row(1).hidden && translatedCaption(), "sentence override scope");
    document.querySelector('.cue[data-i="1"] .tm').click();
    check(pressed("cueEnglish") && !translatedCaption(), "other sentence inherits global mode");
    document.querySelector('.cue[data-i="0"] .tm').click();
    check(pressed("cueBilingual") && translatedCaption(), "sentence override survives navigation");
    button("modeBilingual").click();
    check(!row(0).hidden && !row(1).hidden, "global change resets sentence overrides");
    button("cueEnglish").click();
    check(row(0).hidden && !row(1).hidden && !translatedCaption(), "local English only");
    key("c");
    check(pressed("modeEnglish") && row(0).hidden && row(1).hidden, "C shortcut synchronizes modes");
    button("dictBtn").click();
    const input = button("dictInput");
    input.value = "unfinished answer";
    button("cueBilingual").click();
    button("modeBilingual").click();
    check(button("dictBtn").getAttribute("aria-pressed") === "true", "switch exited dictation");
    check(input.value === "unfinished answer", "switch cleared dictation input");
    check(getComputedStyle(button("capEn")).filter.includes("blur"), "dictation answer is concealed");
    const caption = button("caption");
    caption.style.width = "600px";
    check(Math.abs(document.querySelector(".caption-modes").getBoundingClientRect().top -
      button("capEn").getBoundingClientRect().top) < 1, "controls are not top-aligned");
    caption.style.width = "260px";
    const box = caption.getBoundingClientRect();
    const controls = document.querySelector(".caption-modes").getBoundingClientRect();
    const english = button("capEn").getBoundingClientRect();
    check(controls.left >= box.left && controls.right <= box.right, "narrow controls overflow");
    check(controls.bottom <= english.top || controls.left >= english.right, "narrow controls overlap caption");
    output.textContent = "PASS";
  } catch (error) {
    output.textContent = "FAIL: " + error.message;
  }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Chromium is not installed")
@pytest.mark.parametrize("initial", ["bilingual", "english"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_player_subtitle_modes(tmp_path, initial, theme):
    cues = [
        {"i": 0, "start": 0, "end": 2, "text": "Hello world.", "zh": "你好世界。",
         "seg": [{"s": 0, "e": 5, "zh": "你好"}, {"s": 6, "e": 11, "zh": "世界"}],
         "marks": [{"s": 0, "e": 5, "key": "p:hello", "type": "phrase"}],
         "notes": {"p:hello": {"type": "phrase", "en": "Hello", "zh": "你好"}}},
        {"i": 1, "start": 2, "end": 4, "text": "Another day.", "zh": "又一天。",
         "seg": [{"s": 0, "e": 11, "zh": "又一天"}], "marks": [], "notes": {}},
    ]
    payload = {"title": "Test", "cues": cues, "translator": "api", "lang": "zh-CN"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/player/demo":
                page = (STATIC / "player.html").read_text(encoding="utf-8")
                body = page.replace("</head>", PREPARE + "</head>").replace("</body>", CHECK + "</body>")
                self.respond(body.encode(), "text/html; charset=utf-8")
            elif route.startswith("/static/"):
                self.respond((STATIC / route.removeprefix("/static/")).read_bytes(),
                             "text/css" if route.endswith(".css") else "text/javascript")
            elif route == "/api/video/demo":
                self.respond(json.dumps(payload).encode(), "application/json")
            elif route in ("/api/vocab", "/api/sentences"):
                self.respond(b"[]", "application/json")
            elif route == "/api/language":
                self.respond(b'{"native":"zh-CN","nativeOptions":{}}', "application/json")
            else:
                self.respond(b"{}", "application/json")

        def do_POST(self):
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
            f"--user-data-dir={tmp_path / 'chrome-profile'}", "--window-size=1200,900",
            "--virtual-time-budget=8000", "--dump-dom",
            f"http://127.0.0.1:{server.server_port}/player/demo?initial={initial}&theme={theme}",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    match = re.search(r'<output id="subtitle-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr
