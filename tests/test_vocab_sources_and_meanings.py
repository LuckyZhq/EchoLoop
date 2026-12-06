import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import urlopen

import pytest

from echoloop import classics, reading, server
from test_module_pages import CHROME, STATIC

ERROR_CAPTURE = """
<script>
window.pageErrors = [];
window.addEventListener("error", event => window.pageErrors.push(event.message));
window.addEventListener("unhandledrejection", event => window.pageErrors.push(String(event.reason?.stack || event.reason)));
</script>
"""


def test_vocab_with_sources_enriches_titles_and_caches_reads(tmp_path, monkeypatch):
    lib = tmp_path / "library"
    art_dir = tmp_path / "articles"
    vid_dir = lib / "vid_live"
    vid_dir.mkdir(parents=True)
    (vid_dir / "data.json").write_text(
        json.dumps({"id": "vid_live", "title": "How to Speak", "video": "video.mp4",
                    "cues": [{"i": 0, "start": 10.0, "end": 12.0, "text": "Let us begin."}]}),
        encoding="utf-8",
    )
    (vid_dir / "video.mp4").write_bytes(b"mp4")

    monkeypatch.setattr(server, "LIBRARY_DIR", lib)
    monkeypatch.setattr(reading, "ARTICLES_DIR", art_dir)

    reading.save_article({"id": "a000000000001", "section": "custom", "title": "Sleep Science", "cues": []})
    reading.save_article({
        "id": "a000000000002", "section": "classic", "bookId": "pride", "chapterIndex": 1,
        "title": "Chapter 1", "cues": [],
    })
    monkeypatch.setattr(classics, "BOOKS", [{"id": "pride", "title": "Pride and Prejudice", "zhTitle": "傲慢与偏见"}])

    load_article_calls = []
    orig_load_article = reading.load_article

    def counting_load_article(aid):
        load_article_calls.append(aid)
        return orig_load_article(aid)

    book_info_calls = []
    orig_book_info = classics.classic_book_info

    def counting_book_info(bid):
        book_info_calls.append(bid)
        return orig_book_info(bid)

    monkeypatch.setattr(reading, "load_article", counting_load_article)
    monkeypatch.setattr(classics, "classic_book_info", counting_book_info)

    sample_vocab = [
        {"en": "let", "status": "learning", "sources": ["video", "cet6"], "videoId": "vid_live", "time": 10.0},
        {"en": "delvid", "status": "learning", "sources": ["video"], "videoId": "vid_gone", "time": 2.0},
        {"en": "sleep", "status": "learning", "sources": ["article", "saved"], "articleId": "a000000000001", "sentenceIndex": 3},
        {"en": "pride", "status": "learning", "sources": ["article"], "articleId": "a000000000002", "sentenceIndex": 0},
        {"en": "prejudice", "status": "learning", "sources": ["article"], "articleId": "a000000000002", "sentenceIndex": 5},
        {"en": "missing", "status": "learning", "sources": ["article"], "articleId": "a000000000099", "sentenceIndex": 1},
    ]
    monkeypatch.setattr(server, "load_vocab", lambda: [dict(item) for item in sample_vocab])

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with urlopen(f"http://127.0.0.1:{httpd.server_port}/api/vocab", timeout=5) as resp:
            items = json.loads(resp.read().decode("utf-8"))
    finally:
        httpd.shutdown()
        httpd.server_close()

    by_en = {item["en"]: item for item in items}
    assert by_en["let"]["videoGone"] is False
    assert by_en["let"]["sourceKind"] == "video"
    assert by_en["let"]["sourceTitle"] == "How to Speak"
    assert by_en["let"]["clip"]["src"] == "/media/vid_live/video.mp4"
    assert by_en["let"]["sources"] == ["video", "cet6"]

    assert by_en["delvid"]["videoGone"] is True
    assert "sourceTitle" not in by_en["delvid"]

    assert by_en["sleep"]["articleGone"] is False
    assert by_en["sleep"]["sourceKind"] == "article"
    assert by_en["sleep"]["sourceTitle"] == "Sleep Science"

    assert by_en["pride"]["articleGone"] is False
    assert by_en["pride"]["sourceKind"] == "article"
    assert by_en["pride"]["sourceTitle"] == "《傲慢与偏见》· Chapter 1"
    assert by_en["prejudice"]["sourceTitle"] == "《傲慢与偏见》· Chapter 1"

    assert by_en["missing"]["articleGone"] is True
    assert "sourceTitle" not in by_en["missing"]

    # Local request cache avoids reading the same article or book twice
    assert load_article_calls.count("a000000000002") == 1
    assert book_info_calls.count("pride") == 1


def _run_chrome(tmp_path, profile, url, width):
    result = subprocess.run(
        [
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / profile}", f"--window-size={width},900",
            "--virtual-time-budget=9000", "--dump-dom", url,
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35, check=True,
    )
    match = re.search(r'<output id="upgrade-test">(.*?)</output>', result.stdout, re.S)
    assert match, result.stdout[-800:]
    assert match.group(1) == "PASS", match.group(1)


VOCAB_AND_POS_CHECK = """
<output id="upgrade-test">WAITING</output>
<script>
(async () => {
  const out = document.querySelector("#upgrade-test");
  const check = (cond, msg) => { if (!cond) throw new Error(msg); };
  const waitFor = async fn => {
    for (let i = 0; i < 120 && !fn(); i++) await new Promise(r => setTimeout(r, 25));
    check(fn(), "timed out");
  };
  try {
    await waitFor(() => document.querySelectorAll("#list .vitem").length === 5);
    const items = [...document.querySelectorAll("#list .vitem")];
    const html = document.querySelector("#list").innerHTML;

    // 1. Video source jump + extra tags without duplicate 视频
    const videoLink = items[0].querySelector(".source-jump");
    check(videoLink && videoLink.getAttribute("href") === "/player/vid_live?t=12.5", "video jump href");
    check(videoLink.textContent.trim() === "《How to Speak》 ↗", "video title: " + videoLink.textContent);
    const videoSourceText = items[0].querySelector(".source-tags").textContent;
    check(videoSourceText.includes("来源：视频 ·") && videoSourceText.includes("六级") && videoSourceText.includes("收藏"), "extra tags: " + videoSourceText);
    check(videoSourceText.match(/视频/g).length === 1, "no duplicate 视频: " + videoSourceText);

    // 2. Classic article jump without double 《《
    const classicLink = items[1].querySelector(".source-jump");
    check(classicLink && classicLink.getAttribute("href") === "/reading/a000000000002#s4", "classic href");
    check(classicLink.textContent.trim() === "《傲慢与偏见》· Chapter 1 ↗", "classic title: " + classicLink.textContent);

    // 3. Deleted video & deleted article
    check(items[2].querySelector(".source-tags").textContent === "来源：视频（已删除）", "deleted video text");
    check(!items[2].querySelector(".source-jump"), "no jump for deleted video");
    check(items[3].querySelector(".source-tags").textContent.includes("来源：文章（已删除） · 雅思"), "deleted article text");
    check(!items[3].querySelector('.ops a[href^="/reading/"]'), "no 原文 btn when articleGone");

    // 4. Multi-POS parsing & normalization + XSS safety
    const rows0 = [...items[0].querySelectorAll(".meaning-row")];
    check(rows0.length === 2, "2 POS rows for let");
    check(rows0[0].querySelector(".pos-tag").dataset.pos === "v" && rows0[0].querySelector(".pos-tag").textContent === "vt.", "vt tag");
    check(rows0[0].querySelector(".meaning-text").textContent === "让；假设；出租", "semicolons normalized: " + rows0[0].querySelector(".meaning-text").textContent);
    check(rows0[1].querySelector(".pos-tag").dataset.pos === "v" && rows0[1].querySelector(".pos-tag").textContent === "vi.", "vi tag");
    check(rows0[1].querySelector(".meaning-text").textContent === "出租；被承包", "vi text");

    // 5. Plain phrase & English definition preservation
    check(items[2].querySelector(".meaning-plain")?.textContent === "放弃；认输", "plain phrase");
    check(!items[2].querySelector(".pos-tag"), "plain phrase has no pos-tag");
    const enDef = items[3].querySelector(".meaning-text")?.textContent;
    check(enDef === "act of moving; run quickly", "English def semicolon preserved: " + enDef);

    // 6. XSS safety
    check(!window.__xssTriggered, "XSS blocked");
    check(items[4].querySelector(".meaning-text").textContent.includes("<img"), "XSS escaped as text");

    // 7. All 20 POS abbreviations & color groups + case-insensitivity
    const expected = [
      ["n.", "n"], ["pl.", "n"],
      ["v.", "v"], ["VT.", "v"], ["vi.", "v"], ["aux.", "v"], ["Modal.", "v"], ["link-v.", "v"],
      ["a.", "adj"], ["adj.", "adj"],
      ["ad.", "adv"], ["adv.", "adv"],
      ["prep.", "prep"], ["conj.", "conj"],
      ["pron.", "pron"], ["art.", "pron"], ["det.", "pron"],
      ["num.", "other"], ["int.", "other"], ["abbr.", "other"],
    ];
    for (const [pos, grp] of expected) {
      check(posGroup(pos) === grp, `posGroup(${pos}) !== ${grp}`);
    }

    // 8. Theme switch (light) + mobile overflow check
    document.documentElement.dataset.theme = "light";
    check(getComputedStyle(rows0[0].querySelector(".pos-tag")).color !== "", "light theme pos color");
    check(document.documentElement.scrollWidth <= document.documentElement.clientWidth, "no horizontal overflow");
    check(!window.pageErrors.length, window.pageErrors.join("; "));
    out.textContent = "PASS";
  } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
})();
</script>
"""


PAGES_CHECK = """
<output id="upgrade-test">WAITING</output>
<script>
(async () => {
  const out = document.querySelector("#upgrade-test");
  const check = (cond, msg) => { if (!cond) throw new Error(msg); };
  const waitFor = async fn => {
    for (let i = 0; i < 120 && !fn(); i++) await new Promise(r => setTimeout(r, 25));
    check(fn(), "timed out");
  };
  try {
    const page = document.body.dataset.checkPage;
    if (page === "review") {
      await waitFor(() => !document.querySelector("#card").hidden);
      check(document.querySelectorAll("#sentence .pos-tag").length === 2, "no-sentence prompt formatted");
      document.querySelector("#showBtn").click();
      await waitFor(() => !document.querySelector("#answer").hidden);
      check(document.querySelectorAll("#meaning .pos-tag").length === 2, "review #meaning formatted");
      check(document.querySelector("#meaning").textContent.includes("让；假设"), "review meaning normalized");
    } else if (page === "wordbook") {
      await waitFor(() => document.querySelectorAll("#upcoming .book-word").length === 1);
      check(document.querySelectorAll("#upcoming .book-meaning .pos-tag").length === 2, "wordbook meaning formatted");
    } else if (page === "player") {
      await waitFor(() => document.querySelector("#notes .note"));
      check(document.querySelectorAll("#notes .note .zh .pos-tag").length === 2, "player noteHtml formatted");
      document.querySelector("#analyze").click();
      await waitFor(() => document.querySelector("#lessonCards .pos-tag"));
      check(document.querySelector("#lessonCards .pos-tag").dataset.pos === "v", "player lesson posTagHtml");
    } else if (page === "article") {
      await waitFor(() => document.querySelector("#s0"));
      document.querySelector(".article-body .w").click();
      await waitFor(() => document.querySelector("#pop.show"));
      check(document.querySelectorAll("#pop .pos-tag").length === 2, "article popup noteHtml formatted");
      document.querySelector("#panelBtn").click();
      await waitFor(() => document.querySelector("#lessonCards .pos-tag"));
      check(document.querySelector("#lessonCards .pos-tag").dataset.pos === "adj", "article lesson posTagHtml");
    }
    check(document.documentElement.scrollWidth <= document.documentElement.clientWidth, "no overflow");
    check(!window.pageErrors.length, window.pageErrors.join("; "));
    out.textContent = "PASS";
  } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
})();
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
@pytest.mark.parametrize("width", [1280, 390])
def test_vocab_page_sources_and_pos_rendering(tmp_path, width):
    vocab_payload = [
        {"en": "let", "phonetic": "let", "status": "learning", "sources": ["video", "cet6", "saved"],
         "videoId": "vid_live", "videoGone": False, "sourceKind": "video", "sourceTitle": "How to Speak",
         "time": 12.5, "zh": "vt. 让; 假设; 出租  vi. 出租; 被承包"},
        {"en": "prejudice", "status": "learning", "sources": ["article"],
         "articleId": "a000000000002", "articleGone": False, "sourceKind": "article",
         "sourceTitle": "《傲慢与偏见》· Chapter 1", "sentenceIndex": 4, "zh": "n. 偏见；成见"},
        {"en": "give up", "type": "phrase", "status": "learning", "sources": ["video"],
         "videoId": "vid_gone", "videoGone": True, "zh": "放弃; 认输"},
        {"en": "swift", "status": "learning", "sources": ["article", "ielts"],
         "articleId": "a000000000099", "articleGone": True, "zh": "n. act of moving; run quickly"},
        {"en": "xss", "status": "learning", "sources": ["saved"],
         "zh": "n. <img src=x onerror=\"window.__xssTriggered=1\">; 测试"},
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
            if path == "/vocab":
                html = (STATIC / "vocab.html").read_text(encoding="utf-8")
                self.respond(html.replace("</head>", ERROR_CAPTURE + "</head>").replace("</body>", VOCAB_AND_POS_CHECK + "</body>").encode(), "text/html; charset=utf-8")
            elif path.startswith("/static/"):
                ctype = "text/css" if path.endswith(".css") else "text/javascript"
                self.respond((STATIC / path.removeprefix("/static/")).read_bytes(), ctype)
            elif path == "/api/vocab":
                self.respond(vocab_payload)
            elif path == "/api/sidebar":
                self.respond({"recent": [], "mistakes": 0, "review": 0})
            elif path == "/api/language":
                self.respond({"native": "zh-CN", "ui": "zh-CN", "nativeOptions": {}, "uiOptions": {}})
            else:
                self.respond({})

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        _run_chrome(tmp_path, f"vocab-{width}", f"http://127.0.0.1:{srv.server_port}/vocab", width)
    finally:
        srv.shutdown()
        t.join()
        srv.server_close()


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
@pytest.mark.parametrize("page,route", [
    ("review", "/review"),
    ("wordbook", "/wordbook"),
    ("player", "/player/demo"),
    ("article", "/reading/a0123456789ab"),
])
def test_pos_tags_across_study_pages(tmp_path, page, route):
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
            if path == route:
                filename = {"review": "review.html", "wordbook": "wordbook.html", "player": "player.html", "article": "article.html"}[page]
                html = (STATIC / filename).read_text(encoding="utf-8")
                html = html.replace("<body>", f'<body data-check-page="{page}">')
                self.respond(html.replace("</head>", ERROR_CAPTURE + "</head>").replace("</body>", PAGES_CHECK + "</body>").encode(), "text/html; charset=utf-8")
            elif path.startswith("/static/"):
                ctype = "text/css" if path.endswith(".css") else "text/javascript"
                self.respond((STATIC / path.removeprefix("/static/")).read_bytes(), ctype)
            elif path == "/api/review":
                self.respond({
                    "total": 1, "reviewedToday": 0, "mature": 0, "book": None, "breakdown": None, "reserve": [],
                    "cards": [{
                        "en": "let", "phonetic": "let", "zh": "vt. 让; 假设  vi. 出租",
                        "isNew": True, "sentence": "", "spans": [],
                        "preview": {"again": "10分钟", "hard": "1天", "good": "1天", "easy": "4天"},
                    }],
                })
            elif path == "/api/wordbook":
                self.respond({
                    "state": {"book": "cet4"}, "perDay": 10, "easyLimit": 0,
                    "books": [{"id": "cet4", "bookTitle": "四级", "bookLevel": "CET4", "bookDesc": "d", "total": 10, "learning": 1, "known": 0, "left": 9}],
                    "upcoming": [{"en": "let", "phonetic": "let", "zh": "vt. 让; 假设  vi. 出租"}],
                })
            elif path == "/api/video/demo":
                self.respond({
                    "id": "demo", "title": "Demo", "video": "test.mp4",
                    "cues": [{"i": 0, "start": 0, "end": 2, "text": "Let us run.", "zh": "让我们跑。",
                              "marks": [{"s": 0, "e": 3, "key": "w:let", "type": "word"}],
                              "notes": {"w:let": {"type": "word", "en": "let", "zh": "vt. 让; 假设  vi. 出租"}}}],
                })
            elif path == "/api/reading/a0123456789ab":
                self.respond({
                    "id": "a0123456789ab", "section": "custom", "title": "Article", "content_status": "enriched",
                    "cues": [{"i": 0, "p": 0, "text": "Swift birds fly.", "zh": "敏捷的鸟儿飞翔。", "marks": [], "notes": {}}],
                })
            elif path == "/api/lookup":
                self.respond({"en": "swift", "zh": "a. 敏捷的; 迅速的  adv. 迅速地", "phonetic": "swɪft", "tags": []})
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
            if length:
                self.rfile.read(length)
            path = urlsplit(self.path).path
            if path == "/api/sentence/analyze":
                self.respond({
                    "source": "local",
                    "sentence": "Swift birds fly.",
                    "translation": "敏捷的鸟儿飞翔。",
                    "structure": [],
                    "vocabulary": [{"word": "swift", "pos": "a." if page == "article" else "v.", "meaning": "敏捷的"}],
                    "expressions": [],
                })
            else:
                self.respond({})

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        _run_chrome(tmp_path, f"page-{page}", f"http://127.0.0.1:{srv.server_port}{route}", 390)
    finally:
        srv.shutdown()
        t.join()
        srv.server_close()
