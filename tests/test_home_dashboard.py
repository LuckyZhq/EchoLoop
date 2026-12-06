import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.request import Request, urlopen

import pytest

from echoloop import classics, i18n, plan, reading, server, words

STATIC = Path(__file__).resolve().parents[1] / "src" / "echoloop" / "static"
CHROME = next((path for path in (
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
    str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
) if path and Path(path).is_file()), None)
NODE = shutil.which("node")


def _call(url, method="GET", data=None, headers=None):
    req = Request(url, method=method, data=data, headers=headers or {})
    with urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read().decode("utf-8")) if "application/json" in (r.headers.get("Content-Type") or "") else r.read().decode("utf-8")


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    lib = tmp_path / "library"
    art = tmp_path / "articles"
    lib.mkdir()
    art.mkdir()
    monkeypatch.setattr(i18n, "LIBRARY_DIR", lib)
    monkeypatch.setattr(i18n, "SETTINGS_PATH", lib / "language.json")
    monkeypatch.setattr(plan, "LIBRARY_DIR", lib)
    monkeypatch.setattr(plan, "ACTIVITY_PATH", lib / "activity.json")
    monkeypatch.setattr(server, "LIBRARY_DIR", lib)
    monkeypatch.setattr(server, "RECENT_PATH", lib / "recent.json")
    monkeypatch.setattr(reading, "ARTICLES_DIR", art)
    monkeypatch.setattr(words.config, "LIBRARY_DIR", lib)
    monkeypatch.setattr(classics, "BOOKS", [])
    from echoloop import placement
    monkeypatch.setattr(placement, "LIBRARY_DIR", lib)
    monkeypatch.setattr(placement, "PROFILE_PATH", lib / "profile.json")
    return lib, art


@pytest.fixture
def live_server(isolated_env):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", isolated_env
    httpd.shutdown()


def test_plan_days_param_and_clamping(live_server):
    base, (lib, _) = live_server
    now = time.time()
    plan.log_activity("listen", 900, now - 5 * 86400)
    plan.log_activity("read", 600, now)
    plan.log_activity("review", 4, now)

    status, default_data = _call(f"{base}/api/plan")
    assert status == 200 and len(default_data["history"]) == 30

    status, half_year = _call(f"{base}/api/plan?days=182")
    assert status == 200 and len(half_year["history"]) == 182
    assert half_year["history"][-1]["readMin"] == 10.0
    assert half_year["history"][-1]["review"] == 4
    assert half_year["history"][-6]["listenMin"] == 15.0
    assert half_year["history"][0]["listenMin"] == 0

    assert len(_call(f"{base}/api/plan?days=0")[1]["history"]) == 1
    assert len(_call(f"{base}/api/plan?days=999")[1]["history"]) == 365
    assert len(_call(f"{base}/api/plan?days=invalid")[1]["history"]) == 30


def test_language_confirmed_lifecycle(live_server):
    base, (lib, _) = live_server
    # Fresh install even with Accept-Language remains unconfirmed until explicitly saved.
    _, lang = _call(f"{base}/api/language", headers={"Accept-Language": "ja-JP,ja;q=0.9"})
    assert lang["native"] == "ja" and lang["confirmed"] is False

    # Saving via POST /api/language marks confirmed=True.
    headers = {"Origin": base, "Content-Type": "application/json"}
    _, saved = _call(f"{base}/api/language", method="POST", data=json.dumps({"native": "zh-CN", "ui": "zh-CN"}).encode(), headers=headers)
    assert saved["confirmed"] is True
    assert _call(f"{base}/api/language")[1]["confirmed"] is True

    # Legacy language.json without "confirmed" key defaults to True.
    (lib / "language.json").write_text('{"ui": "en", "native": "en"}', encoding="utf-8")
    assert _call(f"{base}/api/language")[1]["confirmed"] is True

    # Legacy library with existing study data and no language.json defaults to True.
    (lib / "language.json").unlink()
    (lib / "demo-vid").mkdir()
    (lib / "demo-vid" / "data.json").write_text("{}", encoding="utf-8")
    assert _call(f"{base}/api/language")[1]["confirmed"] is True


def test_root_serves_dashboard_and_home_recent(live_server):
    base, (lib, art) = live_server
    _, root_html = _call(f"{base}/")
    assert "dash-wrap" in root_html and "firstLangDialog" in root_html
    _, goals_html = _call(f"{base}/goals")
    assert "5 分钟词汇测试" in goals_html

    # Empty library -> null cards.
    assert _call(f"{base}/api/home/recent")[1] == {"video": None, "reading": None}

    # Add watched video with thumbnail and a classic book with progress.
    vdir = lib / "vid1"
    vdir.mkdir()
    (vdir / "data.json").write_text(json.dumps({"id": "vid1", "title": "TED Talk", "duration": 600.0, "cues": []}), encoding="utf-8")
    (vdir / "thumb.jpg").write_bytes(b"jpg")
    server.touch_recent("vid1", 125.4)

    ch1 = "a000000000001"
    ch2 = "a000000000002"
    reading.save_article({"id": ch1, "section": "classic", "bookId": "book1", "chapterIndex": 1, "title": "Chapter 1", "cues": [{"i": 0, "p": 0, "text": "One."}]})
    reading.save_article({"id": ch2, "section": "classic", "bookId": "book1", "chapterIndex": 2, "title": "Chapter 2", "cues": [{"i": 0, "p": 0, "text": "Two."}]})
    classics.BOOKS = [{
        "id": "book1", "title": "Pride and Prejudice", "zhTitle": "傲慢与偏见", "author": "Jane Austen",
        "chapters": [
            {"chapterIndex": 1, "title": "Chapter 1", "text": "One."},
            {"chapterIndex": 2, "title": "Chapter 2", "text": "Two."},
        ],
    }]
    reading.mark_progress(ch1, completed=True)
    reading.mark_progress(ch2, completed=False)

    _, recent = _call(f"{base}/api/home/recent")
    assert recent["video"] == {
        "id": "vid1", "title": "TED Talk", "thumb": "/media/vid1/thumb.jpg",
        "time": 125.4, "duration": 600.0, "percent": 21, "href": "/player/vid1?t=125",
    }
    assert recent["reading"]["kind"] == "book"
    assert recent["reading"]["title"] == "傲慢与偏见"
    assert recent["reading"]["chapterTitle"] == "Chapter 2"
    assert recent["reading"]["percent"] == 50
    assert recent["reading"]["href"] == f"/reading/{ch2}"


@pytest.mark.skipif(not NODE, reason="Node is not installed")
def test_home_js_parses_in_all_ui_languages():
    home_js = STATIC / "js" / "pages" / "home.js"
    sources = [
        {"name": f"home.js:{lang}", "source": i18n.page(home_js, lang).decode("utf-8")}
        for lang in i18n.UI_LANGS
    ]
    script = """
import fs from "node:fs";
import vm from "node:vm";
for (const {name, source} of JSON.parse(fs.readFileSync(0, "utf8"))) {
  try { new vm.SourceTextModule(source); }
  catch (error) { console.error(name + ": " + error.message); process.exitCode = 1; }
}
"""
    res = subprocess.run([NODE, "--experimental-vm-modules", "--input-type=module", "-e", script],
                         input=json.dumps(sources), capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert res.returncode == 0, res.stderr


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_home_dashboard_e2e_browser(tmp_path):
    today = datetime.now().date()
    history_182 = []
    for i in range(181, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        listen_m = 20.0 if i in (0, 1, 2, 10) else 0.0
        read_m = 10.0 if i in (0, 5) else 0.0
        history_182.append({"date": d, "listenMin": listen_m, "readMin": read_m, "dictate": 4 if i == 0 else 0, "review": 8 if i == 0 else 0, "new": 5 if i == 0 else 0})

    mock_script = f"""
<script>
window.pageErrors = [];
window.addEventListener("error", e => window.pageErrors.push(e.message));
window.addEventListener("unhandledrejection", e => window.pageErrors.push(String(e.reason?.stack || e.reason)));
window.__mode = new URLSearchParams(location.search).get("mode") || "populated";
window.__postedLangs = [];
const HISTORY = {json.dumps(history_182)};
window.fetch = async (url, opts = {{}}) => {{
  const path = String(url).split("?")[0];
  let data = {{}};
  if (path === "/api/language") {{
    if (opts.method === "POST") {{
      window.__postedLangs.push(JSON.parse(opts.body));
      data = {{ native: "en", ui: "en", confirmed: true, nativeOptions: {{"zh-CN":"简体中文","en":"English"}}, uiOptions: {{"zh-CN":"简体中文","en":"English"}}, englishNames: {{"zh-CN":"Simplified Chinese","en":"English"}}, rtl: [] }};
    }} else {{
      const confirmed = window.__mode !== "first_visit";
      data = {{ native: "zh-CN", ui: "zh-CN", confirmed, nativeOptions: {{"zh-CN":"简体中文","en":"English"}}, uiOptions: {{"zh-CN":"简体中文","en":"English"}}, englishNames: {{"zh-CN":"Simplified Chinese","en":"English"}}, rtl: [] }};
    }}
  }} else if (path === "/api/sidebar") {{
    data = {{ recent: [], mistakes: window.__mode === "empty" ? 0 : 2, review: window.__mode === "empty" ? 0 : 4 }};
  }} else if (path === "/api/plan") {{
    data = {{
      streak: window.__mode === "empty" ? 0 : 3,
      stage: {{ id: "basic", name: "基础" }},
      goal: {{ reason: {{ current: window.__mode === "empty" ? null : 425, target: window.__mode === "empty" ? null : 550, daysLeft: window.__mode === "empty" ? null : 42 }} }},
      tasks: [
        {{ id: "review", label: "复习到期的词", href: "/review", unit: "个", done: 2, goal: null, left: 4, complete: false }},
        {{ id: "listen", label: "精听视频", href: "/listening", unit: "分钟", done: 20, goal: 15, complete: true }},
      ],
      history: HISTORY,
    }};
  }} else if (path === "/api/home") {{
    data = window.__mode === "empty"
      ? {{ reviewDue: 0, mistakes: 0, words: 0, phrases: 0 }}
      : {{ reviewDue: 4, mistakes: 2, words: 18, phrases: 5 }};
  }} else if (path === "/api/home/recent") {{
    data = window.__mode === "empty"
      ? {{ video: null, reading: null }}
      : {{
          video: {{ id: "vid1", title: "Science Talk", thumb: "", time: 125.4, duration: 600.0, percent: 21, href: "/player/vid1?t=125" }},
          reading: {{ kind: "book", id: "b1", title: "傲慢与偏见", author: "Jane Austen", cover: "", accentColor: "#a7b6a6", chapterTitle: "Chapter 3", completedChapters: 2, totalChapters: 10, percent: 20, href: "/reading/a000000000003" }}
        }};
  }} else if (path === "/api/profile") {{
    data = window.__mode === "empty"
      ? {{ current: null, target: null, vocabSize: null, mature: [] }}
      : {{ current: 425, target: 550, vocabSize: 4600, mature: ["a", "b", "c"] }};
  }}
  return new Response(JSON.stringify(data), {{ headers: {{"Content-Type": "application/json"}} }});
}};
</script>
"""

    check_script = """
<output id="e2e-result">WAITING</output>
<script>
(async () => {
  const out = document.querySelector("#e2e-result");
  const ok = (cond, msg) => { if (!cond) throw new Error(msg); };
  const wait = async (fn) => {
    for (let i = 0; i < 120 && !fn(); i++) await new Promise(r => setTimeout(r, 25));
    ok(fn(), "timeout waiting for condition");
  };
  try {
    const mode = new URLSearchParams(location.search).get("mode") || "populated";
    if (mode === "first_visit") {
      localStorage.removeItem("langConfirmed");
      await wait(() => document.querySelector("#firstLangDialog")?.open === true);
      document.querySelector("#langKeepBtn").click();
      ok(document.querySelector("#firstLangDialog").open === false, "dialog closed");
      ok(localStorage.getItem("langConfirmed") === "1", "localStorage persisted");
    } else if (mode === "empty") {
      localStorage.setItem("langConfirmed", "1");
      await wait(() => document.querySelector("#continueVideo .continue-empty"));
      const dashText = document.querySelector(".dash-wrap").textContent;
      ok(!dashText.includes("undefined") && !dashText.includes("NaN"), "no undefined/NaN text");
      ok(document.querySelector("#continueReading .continue-empty"), "empty reading guide");
      ok(document.querySelectorAll("#dashPlanTasks .plan-task").length === 3, "3 default tasks");
    } else {
      localStorage.setItem("langConfirmed", "1");
      await wait(() => document.querySelectorAll("#heatmapBoard .hm-cell").length === 182);
      ok(document.querySelector("#dashPrimaryAction").getAttribute("href") === "/review", "primary action review");
      ok(document.querySelector("#continueVideo a.continue-card").getAttribute("href") === "/player/vid1?t=125", "video href");
      ok(document.querySelector("#continueReading a.continue-card").getAttribute("href") === "/reading/a000000000003", "reading href");
      ok(document.querySelector(".workspace-label").getAttribute("aria-current") === "page", "home nav highlighted");
      ok(!document.querySelector(".goal-card").hasAttribute("aria-current"), "goals nav not highlighted on /");
      ok(document.querySelector('#dashShortcuts .nav-badge').textContent.trim() === "2", "mistakes badge");
      // Verify heatmap contrast & theme switching (light -> dark)
      const l0 = document.querySelector(".heatmap-legend .hm-cell.l0");
      const l4 = document.querySelector(".heatmap-legend .hm-cell.l4");
      const lightBg = getComputedStyle(document.body).backgroundColor;
      ok(getComputedStyle(l0).backgroundColor !== getComputedStyle(l4).backgroundColor, "light heatmap l0 vs l4 distinct");
      document.documentElement.dataset.theme = "dark";
      const darkBg = getComputedStyle(document.body).backgroundColor;
      ok(darkBg !== lightBg, "dark theme applied");
      ok(getComputedStyle(l0).backgroundColor !== getComputedStyle(l4).backgroundColor, "dark heatmap l0 vs l4 distinct");
      document.documentElement.dataset.theme = "light";
      // Test metric switch + tooltip hover
      document.querySelector('#heatmapTabs [data-metric="words"]').click();
      ok(document.querySelector('#heatmapTabs [data-metric="words"]').getAttribute("aria-selected") === "true", "metric switched");
      const lastCell = document.querySelector('#heatmapBoard .hm-cell:last-of-type');
      lastCell.dispatchEvent(new PointerEvent("pointermove", { clientX: 200, clientY: 200, bubbles: true }));
      const tip = document.querySelector(".viz-tip");
      ok(tip && !tip.hidden && tip.textContent.includes("精听"), "heatmap tooltip visible");
    }
    ok(document.documentElement.scrollWidth <= window.innerWidth, "no horizontal overflow: " + document.documentElement.scrollWidth + " > " + window.innerWidth);
    ok(!window.pageErrors.length, window.pageErrors.join("; "));
    out.textContent = "PASS";
  } catch (err) {
    out.textContent = "FAIL: " + (err.stack || err.message);
  }
})();
</script>
"""

    from http.server import BaseHTTPRequestHandler
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = self.path.split("?")[0]
            if route.startswith("/static/"):
                f = STATIC / route.removeprefix("/static/")
                if not f.is_file():
                    self.send_error(404)
                    return
                body = f.read_bytes()
                ctype = "text/css" if f.suffix == ".css" else "application/javascript; charset=utf-8"
            else:
                src = (STATIC / "home.html").read_text(encoding="utf-8")
                src = src.replace("</head>", mock_script + "</head>").replace("</body>", check_script + "</body>")
                body = src.encode("utf-8")
                ctype = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{httpd.server_port}"
        for mode, win_size in [("first_visit", "1280,800"), ("empty", "1280,800"), ("populated", "1280,800"), ("populated", "390,844")]:
            user_dir = tmp_path / f"chrome-{mode}-{win_size.replace(',', 'x')}"
            res = subprocess.run([
                CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
                f"--user-data-dir={user_dir}", f"--window-size={win_size}",
                "--virtual-time-budget=5000", "--dump-dom", f"{base}/?mode={mode}",
            ], capture_output=True, text=True, encoding="utf-8", timeout=25)
            assert res.returncode == 0, res.stderr
            assert '<output id="e2e-result">PASS</output>' in res.stdout, f"{mode}@{win_size}: {res.stdout}"
    finally:
        httpd.shutdown()
