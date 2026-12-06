import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import pytest

from echoloop import classics, reading, sentence, server, words
from test_module_pages import CHROME, STATIC


def _post_json(url, payload):
    req = Request(
        url,
        method="POST",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Origin": url.rsplit("/api/", 1)[0], "Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_sentences_with_media_and_analyze_cache(tmp_path, monkeypatch):
    lib = tmp_path / "library"
    art_dir = tmp_path / "articles"
    vid_dir = lib / "vid_live"
    vid_dir.mkdir(parents=True)
    (vid_dir / "data.json").write_text(json.dumps({"id": "vid_live", "title": "How to Speak", "video": "clip.mp4"}), encoding="utf-8")
    (vid_dir / "clip.mp4").write_bytes(b"mp4")

    monkeypatch.setattr(server, "LIBRARY_DIR", lib)
    monkeypatch.setattr(reading, "ARTICLES_DIR", art_dir)
    monkeypatch.setattr(classics, "BOOKS", [{"id": "pride", "title": "Pride and Prejudice", "zhTitle": "傲慢与偏见"}])

    reading.save_article({
        "id": "a000000000001", "section": "classic", "bookId": "pride", "chapterIndex": 1,
        "title": "Chapter 1", "cues": [],
    })

    saved_items = [
        {"id": "s1", "text": "Let us begin now.", "zh": "我们现在开始。", "videoId": "vid_live", "time": 83.0, "end": 86.0, "title": ""},
        {"id": "s2", "text": "Old video line.", "zh": "旧视频句子。", "videoId": "vid_gone", "time": 5.0, "title": "Removed Video"},
        {"id": "s3", "text": "It is a truth universally acknowledged.", "zh": "这是公认的真理。", "articleId": "a000000000001", "sentenceIndex": 0, "title": ""},
        {"id": "s4", "text": "Deleted article line.", "zh": "已删文章句子。", "articleId": "a000000000099", "sentenceIndex": 2, "title": ""},
    ]
    monkeypatch.setattr(words, "load_sentences", lambda: [dict(x) for x in saved_items])

    analyze_calls = []

    def fake_local_lesson(cue, dic, labels=()):
        analyze_calls.append(cue["text"])
        return {
            "source": "local",
            "structure": [{"segment": cue["text"], "role": "整句"}],
            "vocabulary": [{"word": "begin", "lemma": "begin", "pos": "v.", "meaning": "开始", "tags": ["中考"], "phonetic": "bɪˈɡɪn"}],
            "expressions": [{"phrase": "let us", "explanation": "让我们"}],
        }

    monkeypatch.setattr(sentence, "_local_lesson", fake_local_lesson)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with urlopen(f"{base}/api/sentences", timeout=5) as resp:
            items = json.loads(resp.read().decode("utf-8"))
        by_id = {x["id"]: x for x in items}
        assert by_id["s1"]["videoGone"] is False and by_id["s1"]["sourceTitle"] == "How to Speak"
        assert by_id["s1"]["media"] == "/media/vid_live/clip.mp4"
        assert by_id["s2"]["videoGone"] is True and by_id["s2"]["sourceTitle"] == "Removed Video"
        assert by_id["s3"]["articleGone"] is False and by_id["s3"]["sourceTitle"] == "《傲慢与偏见》· Chapter 1"
        assert by_id["s4"]["articleGone"] is True and by_id["s4"]["sourceTitle"] == ""

        # Mutually exclusive validation & 404
        st, _ = _post_json(f"{base}/api/sentence/analyze", {"sentenceId": "s1", "videoId": "vid_live", "index": 0})
        assert st == 400
        st, _ = _post_json(f"{base}/api/sentence/analyze", {"sentenceId": "missing"})
        assert st == 404

        # First analyze generates & writes cache in LIBRARY_DIR / "_sentence_lessons"
        st, res1 = _post_json(f"{base}/api/sentence/analyze", {"sentenceId": "s1", "engine": "local"})
        assert st == 200
        assert res1["sentence"] == "Let us begin now."
        assert res1["translation"] == "我们现在开始。"
        assert res1["cached"] is False
        assert (lib / "_sentence_lessons").is_dir()
        assert len(analyze_calls) == 1

        # Second call hits disk cache
        st, res2 = _post_json(f"{base}/api/sentence/analyze", {"sentenceId": "s1", "engine": "local"})
        assert st == 200
        assert res2["cached"] is True
        assert len(analyze_calls) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()


ERROR_CAPTURE = """
<script>
window.pageErrors = [];
window.addEventListener("error", event => window.pageErrors.push(event.message));
window.addEventListener("unhandledrejection", event => window.pageErrors.push(String(event.reason?.stack || event.reason)));
window.__copied = "";
Object.defineProperty(navigator, "clipboard", {
  value: { writeText: async t => { window.__copied = t; } },
  configurable: true,
});
window.__downloaded = null;
window.__downloadName = "";
const origCreateObjectURL = URL.createObjectURL;
URL.createObjectURL = blob => {
  blob.text().then(t => { window.__downloaded = t; });
  return origCreateObjectURL.call(URL, blob);
};
const origAnchorClick = HTMLAnchorElement.prototype.click;
HTMLAnchorElement.prototype.click = function () {
  if (this.download) { window.__downloadName = this.download; return; }
  return origAnchorClick.apply(this, arguments);
};
</script>
"""

SENTENCES_CHECK = """
<output id="upgrade-test">WAITING</output>
<script>
(async () => {
  const out = document.querySelector("#upgrade-test");
  const check = (cond, msg) => { if (!cond) throw new Error(msg); };
  const waitFor = async fn => {
    for (let i = 0; i < 140 && !fn(); i++) await new Promise(r => setTimeout(r, 25));
    check(fn(), "timed out");
  };
  try {
    await waitFor(() => document.querySelectorAll("#list .sentence-card").length === 4);
    const cards = [...document.querySelectorAll("#list .sentence-card")];

    // 1. Source badges & jump links
    const vidJump = cards[0].querySelector(".source-jump");
    check(vidJump && vidJump.getAttribute("href") === "/player/vid_live?t=83", "video jump href");
    check(vidJump.textContent.includes("《How to Speak》 1:23 ↗"), "video jump text: " + vidJump.textContent);
    check(cards[0].querySelector('.sentence-ops a[href="/player/vid_live?t=83"]'), "跳转视频 button");

    const artJump = cards[1].querySelector(".source-jump");
    check(artJump && artJump.getAttribute("href") === "/reading/a000000000001#s4", "article jump href");
    check(artJump.textContent.includes("《Sleep Science》 ↗"), "article jump text: " + artJump.textContent);
    check(cards[1].querySelector('.sentence-ops a[href="/reading/a000000000001#s4"]'), "跳转原文 button");

    check(cards[2].querySelector(".sentence-source").textContent === "视频（已删除）", "deleted video text");
    check(cards[3].querySelector(".sentence-source").textContent === "文章（已删除）", "deleted article text");

    // 2. Filter tabs & search
    document.querySelector('#sourceTabs [data-source="video"]').click();
    check(document.querySelectorAll("#list .sentence-card").length === 2, "video filter count");
    document.querySelector('#sourceTabs [data-source="article"]').click();
    check(document.querySelectorAll("#list .sentence-card").length === 2, "article filter count");
    document.querySelector('#sourceTabs [data-source="all"]').click();

    const search = document.querySelector("#searchInput");
    search.value = "Sleep Science";
    search.dispatchEvent(new Event("input", { bubbles: true }));
    check(document.querySelectorAll("#list .sentence-card").length === 1, "search by sourceTitle");

    // 3. Export Markdown of filtered items
    document.querySelector("#exportMdBtn").click();
    await waitFor(() => Boolean(window.__downloaded));
    check(window.__downloaded.includes("Sleep") && !window.__downloaded.includes("How to Speak"), "filtered MD export");

    search.value = "";
    search.dispatchEvent(new Event("input", { bubbles: true }));
    check(document.querySelectorAll("#list .sentence-card").length === 4, "clear search");

    // 4. Word click lookup (#pop) + save
    document.querySelector(".sentence-card .sentence-en .w").click();
    await waitFor(() => document.querySelector("#pop.show"));
    check(document.querySelectorAll("#pop .pos-tag").length >= 1, "pop formatted POS tags");

    // 5. Copy button
    document.querySelector('[data-copy="s1"]').click();
    await waitFor(() => window.__copied.includes("Let us begin now."));
    check(window.__copied.includes("我们现在开始。"), "copied zh");

    // 6. Lesson dialog (#lesson): analyze sentenceId, engine switch, force refresh, word lookup inside dialog
    document.querySelector('[data-analyze="s1"]').click();
    await waitFor(() => document.querySelector("#lesson[open]") && document.querySelector("#lessonCards .pos-tag"));
    check(window.__analyzePayloads.some(p => p.sentenceId === "s1"), "analyze sent sentenceId");
    document.querySelector("#lessonCards [data-lesson-word]").click();
    await waitFor(() => document.querySelector("#lesson #pop.show"));
    const sel = document.querySelector("#lessonEngine");
    sel.value = "api";
    sel.dispatchEvent(new Event("change"));
    await waitFor(() => window.__analyzePayloads.some(p => p.engine === "api") && document.querySelector("#lessonRefresh"));
    document.querySelector("#lessonRefresh").click();
    await waitFor(() => window.__analyzePayloads.some(p => p.force === true) && document.querySelector("#lessonRefresh"));
    document.querySelector("#lessonClose").click();
    check(!document.querySelector("#lesson").open, "lesson closed");

    // 7. Practice mode intact
    document.querySelector("#practiceToggle").click();
    await waitFor(() => document.querySelector('[data-practice-input="s1"]'));
    document.querySelector('[data-practice-check="s1"]').click();
    check(!document.querySelector(".sentence-grade"), "empty input blocked");
    document.querySelector('[data-hint="s1"]').click();
    check(document.querySelector(".sentence-hint").textContent.includes("L__"), "first letter hint");
    const pInput = document.querySelector('[data-practice-input="s1"]');
    pInput.value = "Let us begin now.";
    document.querySelector('[data-practice-check="s1"]').click();
    check(document.querySelector(".sentence-grade").textContent.includes("100%"), "practice graded 100%");
    document.querySelector("#practiceToggle").click();
    check(document.querySelectorAll(".sentence-en").length === 4, "exited practice mode");

    // 8. Theme + overflow check
    document.documentElement.dataset.theme = "light";
    check(document.documentElement.scrollWidth <= document.documentElement.clientWidth, "no overflow");
    check(!window.pageErrors.length, window.pageErrors.join("; "));
    out.textContent = "PASS";
  } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
@pytest.mark.parametrize("width", [1280, 390])
def test_sentences_page_upgrade_e2e(tmp_path, width):
    sentences_payload = [
        {"id": "s1", "text": "Let us begin now.", "zh": "我们现在开始。", "videoId": "vid_live",
         "videoGone": False, "articleGone": False, "sourceTitle": "How to Speak", "time": 83, "end": 86, "media": ""},
        {"id": "s2", "text": "Sleep restores energy.", "zh": "睡眠恢复精力。", "articleId": "a000000000001",
         "videoGone": False, "articleGone": False, "sourceTitle": "Sleep Science", "sentenceIndex": 4, "media": ""},
        {"id": "s3", "text": "Gone video line.", "zh": "已删视频。", "videoId": "vid_gone",
         "videoGone": True, "articleGone": False, "sourceTitle": "Gone", "time": 10, "media": ""},
        {"id": "s4", "text": "Gone article line.", "zh": "已删文章。", "articleId": "a000000000099",
         "videoGone": False, "articleGone": True, "sourceTitle": "Gone", "sentenceIndex": 1, "media": ""},
    ]

    class Handler(BaseHTTPRequestHandler):
        def respond(self, val, ctype="application/json"):
            body = val if isinstance(val, bytes) else json.dumps(val).encode()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/sentences":
                html = (STATIC / "sentences.html").read_text(encoding="utf-8")
                hook = ERROR_CAPTURE + """<script>
window.__analyzePayloads = [];
const origFetch = window.fetch.bind(window);
window.fetch = async (url, opts = {}) => {
  if (String(url).includes("/api/sentence/analyze") && opts.body) {
    window.__analyzePayloads.push(JSON.parse(opts.body));
  }
  return origFetch(url, opts);
};
</script>"""
                self.respond(html.replace("</head>", hook + "</head>").replace("</body>", SENTENCES_CHECK + "</body>").encode(), "text/html; charset=utf-8")
            elif path.startswith("/static/"):
                ctype = "text/css" if path.endswith(".css") else "text/javascript"
                self.respond((STATIC / path.removeprefix("/static/")).read_bytes(), ctype)
            elif path == "/api/sentences":
                self.respond(sentences_payload)
            elif path == "/api/lookup":
                self.respond({"en": "let", "zh": "vt. 让; 允许  vi. 出租", "phonetic": "let", "tags": ["中考"]})
            elif path == "/api/vocab":
                self.respond([])
            elif path == "/api/sidebar":
                self.respond({"recent": [], "mistakes": 0, "review": 0})
            elif path == "/api/language":
                self.respond({"native": "zh-CN", "ui": "zh-CN", "nativeOptions": {}, "uiOptions": {}})
            else:
                self.respond({})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            path = urlsplit(self.path).path
            if path == "/api/sentence/analyze":
                eng = body.get("engine") or "local"
                self.respond({
                    "source": eng,
                    "cached": False,
                    "sentence": "Let us begin now.",
                    "translation": "我们现在开始。",
                    "structure": [{"segment": "Let us begin now.", "role": "祈使句"}],
                    "vocabulary": [{"word": "begin", "lemma": "begin", "pos": "v.", "meaning": "开始", "tags": ["中考"], "phonetic": "bɪˈɡɪn"}],
                    "expressions": [{"phrase": "let us", "explanation": "让我们"}],
                    "echoBody": body,
                })
            else:
                self.respond({})

        def log_message(self, *args):
            pass

    # Intercept fetch in browser only to record analyze payloads without stubbing responses
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # Inject tiny fetch spy before SENTENCES_CHECK
        url = f"http://127.0.0.1:{srv.server_port}/sentences"
        result = subprocess.run(
            [
                CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
                f"--user-data-dir={tmp_path / f'sent-{width}'}", f"--window-size={width},900",
                "--virtual-time-budget=12000", "--dump-dom", url,
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35, check=True,
        )
    finally:
        srv.shutdown()
        t.join()
        srv.server_close()
    match = re.search(r'<output id="upgrade-test">(.*?)</output>', result.stdout, re.S)
    assert match, result.stdout[-800:]
    assert match.group(1) == "PASS", match.group(1)
