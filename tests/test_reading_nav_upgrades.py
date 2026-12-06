import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import subprocess

import pytest

from test_module_pages import CHROME, STATIC


def _run_chrome_page(tmp_path, profile_name, base_url, path, width, height=900):
    result = subprocess.run(
        [
            CHROME,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / profile_name}",
            f"--window-size={width},{height}",
            "--virtual-time-budget=9000",
            "--dump-dom",
            f"{base_url}{path}",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=35,
        check=True,
    )
    match = re.search(r'<output id="upgrade-test">(.*?)</output>', result.stdout, re.S)
    assert match, result.stdout[-800:]
    assert match.group(1) == "PASS", match.group(1)


def _make_long_cues():
    # 6 paragraphs, ~150 words each (~900 words total) -> 3 pages in EN (320 budget), 4+ in ZH (220 budget)
    cues = []
    idx = 0
    for p in range(6):
        for s in range(3):
            words = " ".join(f"word{p}_{s}_{k}" for k in range(48))
            text = f"Paragraph {p} sentence {s} has {words}."
            marks = [{"s": 0, "e": 9, "key": f"w:p{p}s{s}", "type": "word"}] if s == 0 else []
            notes = {f"w:p{p}s{s}": {"type": "word", "en": "Paragraph", "zh": f"第{p}段", "rank": 5000, "tags": ["六级"]}} if s == 0 else {}
            cues.append({
                "i": idx,
                "p": p,
                "text": text,
                "zh": f"第 {p} 段第 {s} 句的中文翻译。",
                "marks": marks,
                "notes": notes,
            })
            idx += 1
    return cues


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_sidebar_collapse_desktop_and_mobile(tmp_path):
    prep = """
    <script>
    window.errors = [];
    window.addEventListener("error", e => window.errors.push(e.message));
    window.addEventListener("unhandledrejection", e => window.errors.push(String(e.reason)));
    if (new URLSearchParams(location.search).get("precollapsed") === "1") {
      localStorage.setItem("sidebarCollapsed", "1");
    } else if (new URLSearchParams(location.search).get("reset") === "1") {
      localStorage.removeItem("sidebarCollapsed");
    }
    window.fetch = async url => {
      const p = String(url).split("?")[0];
      let data = {};
      if (p === "/api/sidebar") data = {recent: [], mistakes: 0, review: 0};
      else if (p === "/api/language") data = {native: "zh-CN", ui: "zh-CN", nativeOptions: {}, uiOptions: {}};
      else if (p === "/api/periodicals") data = {categories: [], periodicals: []};
      else if (p === "/api/classics") data = [];
      else if (p === "/api/settings") data = {engine: "local"};
      return new Response(JSON.stringify(data), {headers: {"Content-Type": "application/json"}});
    };
    </script>
    """
    check_desktop = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (async () => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      try {
        const ws = document.querySelector(".workspace");
        const nav = document.querySelector(".workspace-nav");
        const toggle = document.querySelector("#sidebarToggle");
        const expand = document.querySelector("#sidebarExpand");
        ok(toggle && expand, "missing toggle/expand");
        ok(toggle.getAttribute("title") === "收起侧边栏 (⌘\\\\)", "toggle title: " + toggle.getAttribute("title"));
        ok(!ws.classList.contains("sidebar-collapsed"), "initially expanded");
        ok(expand.hidden, "expand initially hidden");
        toggle.click();
        ok(ws.classList.contains("sidebar-collapsed"), "collapsed class");
        ok(document.documentElement.dataset.sidebarCollapsed === "1", "dataset synced");
        ok(localStorage.getItem("sidebarCollapsed") === "1", "localStorage persisted");
        ok(getComputedStyle(nav).display === "none", "nav hidden when collapsed");
        ok(!expand.hidden && getComputedStyle(expand).display !== "none", "expand visible");
        const rect = expand.getBoundingClientRect();
        ok(rect.left >= 0 && rect.left < 40 && rect.top >= 0 && rect.top < 40, "expand top-left");
        expand.click();
        ok(!ws.classList.contains("sidebar-collapsed"), "expanded on click");
        ok(localStorage.getItem("sidebarCollapsed") === "0", "localStorage 0");
        // Test shortcut outside input
        document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "\\\\", code: "Backslash", ctrlKey: true, bubbles: true, cancelable: true}));
        ok(ws.classList.contains("sidebar-collapsed"), "Ctrl+\\\\ collapses");
        // Shortcut inside input should NOT toggle
        const input = document.createElement("input");
        document.body.appendChild(input);
        input.focus();
        input.dispatchEvent(new KeyboardEvent("keydown", {key: "\\\\", code: "Backslash", ctrlKey: true, bubbles: true, cancelable: true}));
        ok(ws.classList.contains("sidebar-collapsed"), "Ctrl+\\\\ ignored inside input");
        input.remove();
        document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "\\\\", code: "Backslash", ctrlKey: true, bubbles: true, cancelable: true}));
        ok(!ws.classList.contains("sidebar-collapsed"), "Ctrl+\\\\ expands");
        ok(document.documentElement.scrollWidth <= window.innerWidth + 1, "desktop overflow");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """
    check_precollapsed = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (() => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      try {
        const ws = document.querySelector(".workspace");
        ok(ws.classList.contains("sidebar-collapsed"), "precollapsed class");
        ok(document.documentElement.dataset.sidebarCollapsed === "1", "precollapsed dataset");
        ok(getComputedStyle(document.querySelector(".workspace-nav")).display === "none", "nav hidden on init");
        ok(!document.querySelector("#sidebarExpand").hidden, "expand visible on init");
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """
    check_mobile = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (() => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      try {
        const nav = document.querySelector(".workspace-nav");
        const toggle = document.querySelector("#sidebarToggle");
        const expand = document.querySelector("#sidebarExpand");
        ok(getComputedStyle(nav).display !== "none", "mobile nav remains visible even when precollapsed");
        ok(getComputedStyle(toggle).display === "none", "mobile hides desktop toggle");
        ok(getComputedStyle(expand).display === "none", "mobile hides desktop expand");
        ok(document.documentElement.scrollWidth <= window.innerWidth + 1, "mobile overflow");
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            qs = urlsplit(self.path).query
            if route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                body = file.read_bytes()
                ctype = "text/css" if file.suffix == ".css" else "application/javascript"
            else:
                html = (STATIC / "reading.html").read_text(encoding="utf-8")
                script = check_mobile if "mobile=1" in qs else (check_precollapsed if "precollapsed=1" in qs else check_desktop)
                body = html.replace("</head>", prep + "</head>").replace("</body>", script + "</body>").encode()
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
        _run_chrome_page(tmp_path, "p1", base, "/reading?reset=1", 1280, 900)
        _run_chrome_page(tmp_path, "p2", base, "/reading?precollapsed=1", 1280, 900)
        _run_chrome_page(tmp_path, "p3", base, "/reading?precollapsed=1&mobile=1", 390, 844)
    finally:
        httpd.shutdown()


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_article_book_pagination_and_compatibility(tmp_path):
    cues = _make_long_cues()
    payload = {
        "id": "a_paged_demo",
        "title": "Paged Classic Chapter",
        "section": "classic",
        "bookId": "book1",
        "chapterIndex": 2,
        "coverImageLocal": "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==",
        "inlineImages": [
            {"localUrl": "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==", "afterParagraphIndex": 3, "alt": "fig3", "caption": "Figure on para 3"}
        ],
        "cues": cues,
        "translator": "local",
        "lang": "zh-CN",
    }
    chapters = [
        {"chapterIndex": 1, "title": "Ch 1", "wordCount": 500, "completedAt": 1},
        {"chapterIndex": 2, "title": "Ch 2", "wordCount": 900, "completedAt": 0},
        {"chapterIndex": 3, "title": "Ch 3", "wordCount": 600, "completedAt": 0},
    ]

    prep = """
    <script>
    localStorage.removeItem("readingPaged");
    localStorage.removeItem("readingSize");
    localStorage.removeItem("readingMarks");
    localStorage.removeItem("sidebarCollapsed");
    localStorage.setItem("readingZh", "0");
    localStorage.setItem("ttsEngine", "system");
    window.errors = [];
    window.spoken = [];
    window.progressPosts = [];
    window.addEventListener("error", e => window.errors.push(e.message));
    window.addEventListener("unhandledrejection", e => window.errors.push(String(e.reason)));
    Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
      getVoices: () => [], cancel: () => {}, speak: u => window.spoken.push(u)
    }});
    const origFetch = window.fetch.bind(window);
    window.fetch = async (url, opts = {}) => {
      const p = String(url).split("?")[0];
      if (p.endsWith("/progress") && (opts.method || "GET") === "POST") {
        window.progressPosts.push(JSON.parse(opts.body));
        return new Response(JSON.stringify({ok: true}), {headers: {"Content-Type": "application/json"}});
      }
      return origFetch(url, opts);
    };
    </script>
    """
    check_script = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (async () => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      const waitFor = async fn => {
        for (let i = 0; i < 100 && !fn(); i++) await new Promise(r => setTimeout(r, 30));
        ok(fn(), "timed out");
      };
      try {
        await waitFor(() => document.querySelector("#s0") && !document.querySelector("#bookPager").hidden && !document.querySelector("#chapterDrawerBtn").hidden);
        ok(document.body.classList.contains("article-paged"), "article-paged class");
        ok(document.querySelector("#pageModeBtn").getAttribute("aria-pressed") === "true", "paged default on");
        ok(!document.querySelector("#articleCover").hidden, "cover visible on page 1");
        ok(document.querySelector("#articleSummary").hidden, "summary hidden on page 1");
        ok(document.querySelector("#chapterNav").hidden, "chapterNav hidden on page 1");
        ok(document.querySelector("#pagePrev").disabled, "prev disabled on page 1");
        ok(!document.querySelector("#pageNext").disabled, "next enabled on page 1");
        const totalOpts = document.querySelector("#pageSelect").options.length;
        ok(totalOpts >= 3, "expected >= 3 pages in EN, got " + totalOpts);
        ok(!document.querySelector("#s15"), "last sentence not on page 1");

        // Fixed book-page height & vertical proportion across desktop and mobile
        const paperRect1 = document.querySelector(".article-paper").getBoundingClientRect();
        const pagerRect1 = document.querySelector("#bookPager").getBoundingClientRect();
        if (window.innerWidth > 700) {
          ok(paperRect1.width <= 741, "desktop paper max-width <= 740: " + paperRect1.width);
          ok(paperRect1.height >= 819 && paperRect1.height <= 1081, "desktop paper height in 820..1080: " + paperRect1.height);
          ok(paperRect1.height > paperRect1.width, "desktop paper portrait ratio: " + paperRect1.width + "x" + paperRect1.height);
        } else {
          ok(paperRect1.height >= 559 && paperRect1.height <= 781, "mobile paper height in 560..780: " + paperRect1.height);
        }

        // no-marks toggles dotted underline on .w.is-learning
        ok(!document.querySelector("#body").classList.contains("no-marks"), "marks on initially");
        ok(document.querySelector("#body .w.is-learning"), "learning word present on page 1");
        ok(getComputedStyle(document.querySelector("#body .w.is-learning")).textDecorationLine.includes("underline"), "learning underline visible when marks on");
        document.querySelector("#marksBtn").click();
        ok(document.querySelector("#body").classList.contains("no-marks"), "no-marks added when marks off");
        ok(getComputedStyle(document.querySelector("#body .w.is-learning")).textDecorationLine === "none", "learning underline hidden when marks off");
        document.querySelector("#marksBtn").click();
        ok(!document.querySelector("#body").classList.contains("no-marks"), "no-marks removed when marks restored");
        ok(getComputedStyle(document.querySelector("#body .w.is-learning")).textDecorationLine.includes("underline"), "learning underline restored when marks on");

        // Inline image on para 3 (#s9-#s11) should NOT be on page 1, and stays with the final slice of para 3 (#s11)
        ok(!document.querySelector(".article-inline-figure"), "inline figure not on page 1");
        location.hash = "#s11";
        window.dispatchEvent(new HashChangeEvent("hashchange"));
        const s11Page = Number(document.querySelector("#pageSelect").value);
        ok(s11Page >= 1 && Boolean(document.querySelector("#s11")) && Boolean(document.querySelector(".article-inline-figure")), "inline figure stays with final slice of para 3 (#s11)");

        // Every page must fit strictly inside #body without a vertical scrollbar (unless a single unsplittable sentence itself exceeds viewport budget)
        const sel = document.querySelector("#pageSelect");
        for (let pi = 0; pi < totalOpts; pi++) {
          sel.value = String(pi);
          sel.dispatchEvent(new Event("change"));
          const bEl = document.querySelector("#body");
          if (bEl.querySelectorAll(".sent").length > 1) {
            ok(bEl.scrollHeight <= bEl.clientHeight, `page ${pi} overflowed: scrollHeight=${bEl.scrollHeight} clientHeight=${bEl.clientHeight}`);
          }
        }

        // Check middle page height & pager bottom alignment relative to .article-paper
        const pagerOffset1 = paperRect1.bottom - pagerRect1.bottom;
        const pagerTopOffset1 = pagerRect1.top - paperRect1.top;
        const midPage = Math.max(1, Math.floor(totalOpts / 2));
        sel.value = String(midPage);
        sel.dispatchEvent(new Event("change"));
        const paperRectMid = document.querySelector(".article-paper").getBoundingClientRect();
        const pagerRectMid = document.querySelector("#bookPager").getBoundingClientRect();
        const midBottomOff = paperRectMid.bottom - pagerRectMid.bottom;
        const midTopOff = pagerRectMid.top - paperRectMid.top;
        ok(Math.abs(paperRectMid.height - paperRect1.height) < 1, "middle page paper height fixed: " + paperRect1.height + " vs " + paperRectMid.height);
        ok(Math.abs(midBottomOff - pagerOffset1) < 1, "middle page pager bottom fixed: p1=" + pagerOffset1 + " mid=" + midBottomOff + " top1=" + pagerTopOffset1 + " topMid=" + midTopOff);
        ok(Math.abs(midTopOff - pagerTopOffset1) < 1, "middle page pager top fixed: " + pagerTopOffset1 + " vs " + midTopOff);

        // Re-pagination keeps anchor sentence across bilingual, font-size, panel, and sidebar toggles
        sel.value = "1";
        sel.dispatchEvent(new Event("change"));
        ok(document.querySelector("#articleCover").hidden, "cover hidden on page 2");
        const anchorId = document.querySelector("#body .sent").id;
        document.querySelector("#bilingualBtn").click();
        const zhOpts = document.querySelector("#pageSelect").options.length;
        ok(zhOpts >= totalOpts, "bilingual pages >= en pages");
        ok(Boolean(document.getElementById(anchorId)), "kept anchor sentence after zh toggle");
        document.querySelector("#englishBtn").click();
        ok(Boolean(document.getElementById(anchorId)), "kept anchor sentence after en restore");

        document.querySelector("#sizeUp").click();
        document.querySelector("#sizeUp").click();
        ok(Boolean(document.getElementById(anchorId)), "kept anchor sentence after sizeUp");
        ok(Math.abs(document.querySelector(".article-paper").getBoundingClientRect().height - paperRect1.height) < 1, "paper height fixed after sizeUp");
        document.querySelector("#sizeDown").click();
        document.querySelector("#sizeDown").click();
        ok(Boolean(document.getElementById(anchorId)), "kept anchor sentence after sizeDown");

        if (window.innerWidth > 1280) {
          document.querySelector("#panelBtn").click();
          ok(Boolean(document.getElementById(anchorId)), "kept anchor sentence after panel toggle");
          document.querySelector("#panelBtn").click();
          document.dispatchEvent(new KeyboardEvent("keydown", {key: "\\\\", ctrlKey: true, bubbles: true, cancelable: true}));
          ok(document.querySelector(".workspace").classList.contains("sidebar-collapsed"), "Ctrl+\\\\ collapsed sidebar");
          ok(Boolean(document.getElementById(anchorId)), "kept anchor sentence after sidebar collapse");
          document.dispatchEvent(new KeyboardEvent("keydown", {key: "\\\\", ctrlKey: true, bubbles: true, cancelable: true}));
          ok(!document.querySelector(".workspace").classList.contains("sidebar-collapsed"), "Ctrl+\\\\ expanded sidebar");
        }

        // Jump to last page via select -> fixed paper height & pager bottom, cover hidden, summary & chapterNav visible, next disabled
        sel.value = String(sel.options.length - 1);
        sel.dispatchEvent(new Event("change"));
        const paperRectLast = document.querySelector(".article-paper").getBoundingClientRect();
        const pagerRectLast = document.querySelector("#bookPager").getBoundingClientRect();
        ok(Math.abs(paperRectLast.height - paperRect1.height) < 1, "last page paper height fixed");
        ok(Math.abs((paperRectLast.bottom - pagerRectLast.bottom) - pagerOffset1) < 1, "last page pager bottom fixed");
        ok(document.querySelector("#pageNext").disabled, "next disabled on last page");
        ok(document.querySelector("#pageChapterHint").hidden, "chapter hint stays hidden on last page");
        ok(!document.querySelector("#articleSummary").hidden, "summary visible on last page");
        ok(!document.querySelector("#chapterNav").hidden, "chapterNav visible on last page");
        const navRect = document.querySelector("#chapterNav").getBoundingClientRect();
        const sumRect = document.querySelector("#articleSummary").getBoundingClientRect();
        ok(Math.abs(navRect.width - paperRectLast.width) < 1 && Math.abs(navRect.left - paperRectLast.left) < 1, "chapterNav aligned with paper");
        ok(Math.abs(sumRect.width - paperRectLast.width) < 1 && Math.abs(sumRect.left - paperRectLast.left) < 1, "articleSummary aligned with paper");
        const pagerCenter = document.querySelector(".book-pager-center").getBoundingClientRect();
        ok(Math.abs((pagerCenter.left + pagerCenter.right) / 2 - (pagerRectLast.left + pagerRectLast.right) / 2) < 2, "pager center is centered");

        // Focus panel cross-page jump back to s0 (page 1)
        document.querySelector("#tabFocus").click();
        const jump0 = document.querySelector('[data-focus-cue="0"]');
        ok(jump0, "focus cue 0 exists");
        jump0.click();
        ok(document.querySelector("#pageSelect").value === "0" && document.querySelector("#s0"), "cross-page focus jump to page 1");

        // Hash jump to #s15 (last page)
        location.hash = "#s15";
        window.dispatchEvent(new HashChangeEvent("hashchange"));
        ok(document.querySelector("#s15") && Number(document.querySelector("#pageSelect").value) > 0, "hash jump flips page");

        // Keyboard PageUp / ArrowLeft flips back; ArrowRight inside .sent does NOT flip page
        const pgBefore = Number(document.querySelector("#pageSelect").value);
        document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "PageUp", bubbles: true, cancelable: true}));
        ok(Number(document.querySelector("#pageSelect").value) === pgBefore - 1, "PageUp flips prev");
        const curSent = document.querySelector("#body .sent");
        curSent.focus();
        const pgAtFocus = Number(document.querySelector("#pageSelect").value);
        curSent.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowRight", bubbles: true, cancelable: true}));
        ok(Number(document.querySelector("#pageSelect").value) === pgAtFocus, "ArrowRight inside .sent stays on page");
        document.body.focus();
        document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowLeft", bubbles: true, cancelable: true}));

        // Continuous TTS advances across page boundary
        document.querySelector("#pageSelect").value = "0";
        document.querySelector("#pageSelect").dispatchEvent(new Event("change"));
        const p1Sents = [...document.querySelectorAll("#body .sent")];
        const lastP1 = p1Sents.at(-1);
        lastP1.focus();
        document.querySelector("#readBtn").click();
        await waitFor(() => window.spoken.length >= 1);
        window.spoken.at(-1).onend();
        await waitFor(() => window.spoken.length >= 2);
        ok(Number(document.querySelector("#pageSelect").value) === 1, "continuous speech turned to page 2");
        ok(document.querySelector(".article-speaking")?.id === "s" + (Number(lastP1.dataset.i) + 1), "next sentence highlighted");
        document.querySelector("#readBtn").click(); // stop speech

        // Toggle to scroll mode and back
        document.querySelector("#pageModeBtn").click();
        ok(localStorage.getItem("readingPaged") === "0", "scroll mode persisted");
        ok(document.querySelector("#bookPager").hidden, "pager hidden in scroll mode");
        ok(Boolean(document.querySelector("#s0")) && Boolean(document.querySelector("#s17")), "all sentences rendered in scroll mode");
        document.querySelector("#pageModeBtn").click();
        ok(localStorage.getItem("readingPaged") === "1", "paged mode restored");

        ok(document.documentElement.scrollWidth <= window.innerWidth + 1, "no horizontal overflow");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/reading/a_paged_demo":
                html = (STATIC / "article.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep + "</head>").replace("</body>", check_script + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                body = file.read_bytes()
                ctype = "text/css" if file.suffix == ".css" else "application/javascript"
            elif route == "/api/reading/a_paged_demo":
                body = json.dumps(payload).encode()
                ctype = "application/json"
            elif route == "/api/classics/book1/chapters":
                body = json.dumps(chapters).encode()
                ctype = "application/json"
            elif route == "/api/classics/book1/progress":
                body = json.dumps({"last_chapter_index": 2, "last_sentence_index": 0, "completed_chapters": [1]}).encode()
                ctype = "application/json"
            elif route == "/api/reading/a_paged_demo/summary":
                body = json.dumps({"saved_word_count": 0, "saved_sentence_count": 0, "saved_words": [], "recommended_words": []}).encode()
                ctype = "application/json"
            elif route == "/api/vocab":
                body = json.dumps([{"en": "sentence", "zh": "句子", "status": "learning"}]).encode()
                ctype = "application/json"
            elif route == "/api/sentences":
                body = b"[]"
                ctype = "application/json"
            elif route == "/api/language":
                body = b'{"native":"zh-CN","nativeOptions":{}}'
                ctype = "application/json"
            elif route == "/api/sidebar":
                body = b'{"recent":[]}'
                ctype = "application/json"
            elif route == "/api/tts/status":
                body = b'{"status":"missing"}'
                ctype = "application/json"
            else:
                body = b"{}"
                ctype = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{httpd.server_port}"
        _run_chrome_page(tmp_path, "art_desktop", base, "/reading/a_paged_demo", 1360, 900)
        _run_chrome_page(tmp_path, "art_mobile", base, "/reading/a_paged_demo", 390, 844)
    finally:
        httpd.shutdown()


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_classic_chapter_list_pagination(tmp_path):
    chapters = [
        {"chapterIndex": i, "title": f"Chapter {i}", "wordCount": 1000 + i, "completedAt": 1 if i < 25 else 0, "readAt": 1 if i == 25 else 0}
        for i in range(1, 46)
    ]
    book_summary = [{
        "id": "pride",
        "title": "Pride and Prejudice",
        "zhTitle": "傲慢与偏见",
        "author": "Jane Austen",
        "description": "Classic novel.",
        "totalChapters": 45,
        "completedChapters": 24,
        "wordCount": 45000,
        "sourceHash": "abc123",
        "removable": True,
        "language": "en",
    }]
    progress = {"updated_at": 1000, "last_chapter_index": 25, "last_sentence_index": 3, "completed_chapters": list(range(1, 25))}

    prep = """
    <script>
    window.errors = [];
    window.addEventListener("error", e => window.errors.push(e.message));
    window.addEventListener("unhandledrejection", e => window.errors.push(String(e.reason)));
    </script>
    """
    check_script = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (async () => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      const waitFor = async fn => {
        for (let i = 0; i < 100 && !fn(); i++) await new Promise(r => setTimeout(r, 30));
        ok(fn(), "timed out");
      };
      try {
        await waitFor(() => document.querySelectorAll("#bookDetail .chapter-row").length === 20);
        // Should land on page 2 (chapters 21..40) because resumeChapter is chapter 25
        const rows2 = [...document.querySelectorAll("#bookDetail .chapter-row")];
        ok(rows2[0].dataset.chapter === "21" && rows2.at(-1).dataset.chapter === "40", "auto landed on resume page 2");
        ok(document.querySelector('.chapter-pager .btn.on')?.dataset.chapterPage === "2", "page 2 active");
        ok(!document.querySelector(".chapter-pager-locate"), "locate button hidden when on resume page");

        // Go to page 1 -> chapters 1..20 + locate button visible
        document.querySelector('.chapter-pager [data-chapter-page="1"]').click();
        const rows1 = [...document.querySelectorAll("#bookDetail .chapter-row")];
        ok(rows1.length === 20 && rows1[0].dataset.chapter === "1" && rows1.at(-1).dataset.chapter === "20", "page 1 has 1..20");
        const locate = document.querySelector(".chapter-pager-locate");
        ok(locate && locate.dataset.chapterPage === "2", "locate button points to page 2");

        // Click locate -> back to page 2
        locate.click();
        ok(document.querySelector('.chapter-pager .btn.on')?.dataset.chapterPage === "2", "locate jumps back to page 2");

        // Go to page 3 -> chapters 41..45 (5 rows), next disabled
        document.querySelector('.chapter-pager [data-chapter-page="3"]').click();
        const rows3 = [...document.querySelectorAll("#bookDetail .chapter-row")];
        ok(rows3.length === 5 && rows3[0].dataset.chapter === "41" && rows3.at(-1).dataset.chapter === "45", "page 3 has 41..45");
        const pagerBtns = [...document.querySelectorAll(".chapter-pager .btn")];
        ok(pagerBtns.find(b => b.textContent.includes("下一页")).disabled, "next disabled on last chapter page");

        ok(document.documentElement.scrollWidth <= window.innerWidth + 1, "no horizontal overflow");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/reading":
                html = (STATIC / "reading.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep + "</head>").replace("</body>", check_script + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                body = file.read_bytes()
                ctype = "text/css" if file.suffix == ".css" else "application/javascript"
            elif route == "/api/classics":
                body = json.dumps(book_summary).encode()
                ctype = "application/json"
            elif route == "/api/classics/pride/chapters":
                body = json.dumps(chapters).encode()
                ctype = "application/json"
            elif route == "/api/classics/pride/progress":
                body = json.dumps(progress).encode()
                ctype = "application/json"
            elif route == "/api/periodicals":
                body = b'{"categories":[],"periodicals":[]}'
                ctype = "application/json"
            elif route == "/api/settings":
                body = b'{"engine":"local"}'
                ctype = "application/json"
            elif route == "/api/sidebar":
                body = b'{"recent":[]}'
                ctype = "application/json"
            elif route == "/api/language":
                body = b'{"native":"zh-CN","ui":"zh-CN","nativeOptions":{},"uiOptions":{}}'
                ctype = "application/json"
            else:
                body = b"{}"
                ctype = "application/json"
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
        _run_chrome_page(tmp_path, "read_desktop", base, "/reading?tab=classics&book=pride", 1280, 900)
        _run_chrome_page(tmp_path, "read_mobile", base, "/reading?tab=classics&book=pride", 390, 844)
    finally:
        httpd.shutdown()


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_sidebar_redesign_and_gold_quotes(tmp_path):
    prep = """
    <script>
    window.errors = [];
    window.addEventListener("error", e => window.errors.push(e.message));
    window.addEventListener("unhandledrejection", e => window.errors.push(String(e.reason)));
    </script>
    """
    check_script = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (async () => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      const waitFor = async fn => {
        for (let i = 0; i < 100 && !fn(); i++) await new Promise(r => setTimeout(r, 30));
        ok(fn(), "timed out");
      };
      try {
        await waitFor(() => document.querySelector("#recentList .recent-item") && document.querySelector("#reviewBadge")?.textContent === "12");
        ok(document.querySelector("#goalLine").textContent.includes("7.5"), "goal rendered after refreshSidebar");
        ok(document.querySelector("#goalMeta").textContent.includes("1 / 3"), "goalMeta rendered");
        ok(!document.querySelector('aside.workspace-nav a[href="/mistakes"]'), "mistakes removed from sidebar");

        const groups = [...document.querySelectorAll(".nav-group-title")].map(el => el.textContent.trim());
        ok(JSON.stringify(groups) === JSON.stringify(["精听精读", "词句积累", "口语写作"]), "3 groups: " + groups);

        const navLabels = [...document.querySelectorAll(".workspace-groups .workspace-link > span:nth-child(2)")].map(el => el.textContent.trim());
        ok(JSON.stringify(navLabels) === JSON.stringify(["视频精听", "文章精读", "语音知识", "今日复习", "单词短语", "金句摘录", "词书", "口语练习", "写作与翻译"]), "9 links: " + navLabels);

        const activeHrefs = [...document.querySelectorAll('.workspace-groups .workspace-link[aria-current="page"]')].map(el => el.getAttribute("href"));
        ok(JSON.stringify(activeHrefs) === JSON.stringify(["/sentences"]), "only /sentences highlighted: " + activeHrefs);

        ok(document.title === "金句摘录", "title updated: " + document.title);
        const tabLabels = [...document.querySelectorAll("#wordTabs a")].map(el => el.textContent.trim());
        ok(tabLabels.includes("单词短语") && tabLabels.includes("金句摘录"), "wordTabs updated: " + tabLabels);
        ok(document.querySelector("#list .empty")?.textContent.includes("金句摘录"), "empty text updated");

        const sentIcon = document.querySelector(".nav-sentences");
        const sentMask = getComputedStyle(sentIcon, "::before").webkitMaskImage || getComputedStyle(sentIcon, "::before").maskImage;
        ok(sentMask && sentMask !== "none", "nav-sentences mask icon defined");

        const navEl = document.querySelector(".workspace-nav");
        const footerRect = document.querySelector(".workspace-footer").getBoundingClientRect();
        if (window.innerWidth > 700) {
          ok(window.innerHeight >= 760, "desktop viewport innerHeight >= 760: " + window.innerHeight);
          ok(navEl.scrollHeight <= navEl.clientHeight + 1, "sidebar fits single screen without scroll: " + navEl.scrollHeight + " vs " + navEl.clientHeight);
          ok(footerRect.bottom <= window.innerHeight + 1, "footer visible inside desktop viewport: " + footerRect.bottom);
        } else {
          const linkRects = [...document.querySelectorAll(".workspace-groups .workspace-link")].map(el => el.getBoundingClientRect());
          ok(linkRects.every(r => Math.abs(r.top - linkRects[0].top) <= 2), "mobile links stay on single row");
          ok(footerRect.right <= window.innerWidth + 1 && footerRect.width > 30, "mobile footer visible");
        }

        ok(document.documentElement.scrollWidth <= window.innerWidth + 1, "no horizontal overflow");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/sentences":
                html = (STATIC / "sentences.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep + "</head>").replace("</body>", check_script + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                body = file.read_bytes()
                ctype = "text/css" if file.suffix == ".css" else "application/javascript"
            elif route == "/api/sidebar":
                body = json.dumps({
                    "mistakes": 4,
                    "review": 12,
                    "goal": {"current": 6, "target": 7.5, "stageLabel": "冲刺", "done": 1, "total": 3},
                    "recent": [{"id": "v1", "title": "Demo video", "time": 30, "duration": 120, "dictated": 1, "cueCount": 10}],
                }).encode()
                ctype = "application/json"
            elif route == "/api/sentences":
                body = b"[]"
                ctype = "application/json"
            elif route == "/api/language":
                body = b'{"native":"zh-CN","ui":"zh-CN","nativeOptions":{},"uiOptions":{}}'
                ctype = "application/json"
            else:
                body = b"{}"
                ctype = "application/json"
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
        _run_chrome_page(tmp_path, "side_desktop", base, "/sentences", 1280, 960)
        _run_chrome_page(tmp_path, "side_mobile", base, "/sentences", 390, 844)
    finally:
        httpd.shutdown()


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_long_paragraph_split_animation_and_edge_clicks(tmp_path):
    # One huge paragraph (like Jane Eyre Ch.1) with 18 sentences + cover + inline image on para 0
    long_cues = [
        {
            "i": idx,
            "p": 0,
            "text": f"Long paragraph sentence {idx} " + " ".join(f"alpha{idx}_{k}" for k in range(28)) + ".",
            "zh": f"长段落第 {idx} 句译文。",
            "marks": [],
            "notes": {},
        }
        for idx in range(18)
    ] + [
        {
            "i": 18,
            "p": 1,
            "text": "Following short paragraph after the long split paragraph.",
            "zh": "紧随长段落之后的短段第一句。",
            "marks": [],
            "notes": {},
        },
        {
            "i": 19,
            "p": 2,
            "text": "Second short paragraph packed on the same continuation page.",
            "zh": "紧接着的第二短段。",
            "marks": [],
            "notes": {},
        },
    ]
    payload = {
        "id": "a_long_para",
        "title": "Jane Eyre Chapter 1",
        "section": "classic",
        "bookId": "book_je",
        "chapterIndex": 1,
        "coverImageLocal": "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==",
        "inlineImages": [
            {"localUrl": "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==", "afterParagraphIndex": 0, "alt": "end", "caption": "End of para 0"}
        ],
        "cues": long_cues,
        "translator": "local",
        "lang": "zh-CN",
    }

    prep = """
    <script>
    localStorage.removeItem("readingPaged");
    localStorage.removeItem("pageTurnAnim");
    localStorage.setItem("readingZh", "0");
    window.errors = [];
    window.addEventListener("error", e => window.errors.push(e.message));
    window.addEventListener("unhandledrejection", e => window.errors.push(String(e.reason)));
    </script>
    """
    check_article = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (async () => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      const waitFor = async fn => {
        for (let i = 0; i < 100 && !fn(); i++) await new Promise(r => setTimeout(r, 30));
        ok(fn(), "timed out");
      };
      try {
        await waitFor(() => document.querySelector("#s0") && !document.querySelector("#bookPager").hidden);
        const totalPages = document.querySelector("#pageSelect").options.length;
        ok(totalPages >= 3, "long paragraph splits into >=3 pages, got " + totalPages);

        // Page 1 must NOT be empty whitespace or hold all 18 sentences; splits cleanly on sentence boundary
        const p1Sents = [...document.querySelectorAll("#body .sent")].map(el => Number(el.dataset.i));
        ok(p1Sents.length >= 2 && p1Sents.length < 18, "page 1 naturally filled with partial sentences: " + p1Sents.length);
        ok(!document.querySelector(".article-inline-figure"), "inline figure NOT rendered on non-final slice");

        // Next page starts at the exact next sentence
        const paper = document.querySelector(".article-paper");
        const edgePrev = document.querySelector("#pageEdgePrev");
        const edgeNext = document.querySelector("#pageEdgeNext");
        ok(edgePrev && edgePrev.hidden === true, "page 1 hides #pageEdgePrev");
        ok(edgeNext && edgeNext.hidden === false, "page 1 shows #pageEdgeNext");
        // At 1360px with sidebar + companion open, reading-col is ~665px (<= 720px), so container query hides outer edges
        ok(getComputedStyle(edgeNext).display === "none", "#pageEdgeNext hidden when reading column <= 720px");

        // Clicking inside .article-paper right edge must NOT flip page anymore
        const narrowRect = paper.getBoundingClientRect();
        const rightX = narrowRect.left + narrowRect.width * 0.92;
        const midY = narrowRect.top + narrowRect.height * 0.5;
        paper.dispatchEvent(new PointerEvent("pointermove", { clientX: rightX, clientY: midY, pointerType: "mouse", bubbles: true }));
        ok(!paper.dataset.edge, "paper hover no longer sets data-edge");
        paper.dispatchEvent(new MouseEvent("click", { clientX: rightX, clientY: midY, bubbles: true, cancelable: true }));
        ok(document.querySelector("#pageSelect").value === "0", "clicking inside paper edge does not flip page");

        // Closing companion panel widens reading-col > 720px, revealing external edge buttons
        document.querySelector("#panelClose").click();
        await waitFor(() => getComputedStyle(edgeNext).display !== "none");
        const p1WideSents = [...document.querySelectorAll("#body .sent")].map(el => Number(el.dataset.i));
        const nextExpected = p1WideSents.at(-1) + 1;
        const paperRect = paper.getBoundingClientRect();

        // Click external #pageEdgeNext -> flips to page 2 with turn-next animation without shifting paper horizontally
        edgeNext.click();
        ok(document.querySelector("#pageSelect").value === "1", "external #pageEdgeNext turns to page 2");
        ok(edgePrev.hidden === false, "page 2 shows #pageEdgePrev");
        ok(Math.abs(paper.getBoundingClientRect().left - paperRect.left) < 0.5, "paper remains centered without horizontal shift");
        ok(Number(document.querySelector("#body .sent").dataset.i) === nextExpected, "page 2 continues at sentence " + nextExpected);
        ok(document.querySelector("#body").classList.contains("turn-next"), "turn-next class applied when pageTurnAnim enabled");
        document.querySelector("#body").dispatchEvent(new AnimationEvent("animationend", { animationName: "page-turn-next" }));
        ok(!document.querySelector("#body").classList.contains("turn-next"), "turn-next cleaned on animationend");

        // Clicking a word inside body near edge opens word card WITHOUT flipping page
        const word = document.querySelector("#body .w[data-w]");
        const wordRect = word.getBoundingClientRect();
        word.dispatchEvent(new MouseEvent("click", { clientX: paperRect.left + 8, clientY: wordRect.top + 2, bubbles: true, cancelable: true }));
        ok(document.querySelector("#pageSelect").value === "1", "clicking .w[data-w] does not flip page");

        // Clicking inside .article-paper left edge must NOT flip page either
        const leftX = paperRect.left + paperRect.width * 0.08;
        paper.dispatchEvent(new MouseEvent("click", { clientX: leftX, clientY: midY, bubbles: true, cancelable: true }));
        ok(document.querySelector("#pageSelect").value === "1", "clicking inside paper left edge does not flip page");

        // Click external #pageEdgePrev -> flips back to page 1 with turn-prev animation
        edgePrev.click();
        ok(document.querySelector("#pageSelect").value === "0", "external #pageEdgePrev returns to page 1");
        ok(edgePrev.hidden === true, "returning to page 1 hides #pageEdgePrev");
        ok(document.querySelector("#body").classList.contains("turn-prev"), "turn-prev class applied");

        // Jump to #s17 (final slice of para 0): renders inline figure AND packs subsequent paragraphs without blank whitespace
        const select = document.querySelector("#pageSelect");
        for (let pi = 0; pi < select.options.length; pi++) {
          select.value = String(pi);
          select.dispatchEvent(new Event("change"));
          const bEl = document.querySelector("#body");
          ok(bEl.scrollHeight <= bEl.clientHeight, `long-para page ${pi} overflowed: scrollHeight=${bEl.scrollHeight} clientHeight=${bEl.clientHeight}`);
        }
        location.hash = "#s17";
        window.dispatchEvent(new HashChangeEvent("hashchange"));
        ok(Boolean(document.querySelector("#s17")) && Boolean(document.querySelector(".article-inline-figure")), "final slice renders sentence 17 and inline figure");
        ok(Boolean(document.querySelector("#s18")), "subsequent paragraph p=1 shares continuation page after split tail");

        // Turning off pageTurnAnim disables animation classes immediately
        localStorage.setItem("pageTurnAnim", "0");
        document.querySelector("#pagePrev").click();
        ok(!document.querySelector("#body").classList.contains("turn-prev"), "turn-prev skipped when pageTurnAnim=0");

        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """
    check_settings = """
    <output id="upgrade-test">WAITING</output>
    <script>
    (async () => {
      const out = document.querySelector("#upgrade-test");
      const ok = (c, m) => { if (!c) throw new Error(m); };
      const waitFor = async fn => {
        for (let i = 0; i < 100 && !fn(); i++) await new Promise(r => setTimeout(r, 30));
        ok(fn(), "timed out");
      };
      try {
        await waitFor(() => {
          const swEl = document.querySelector('[data-preference="pageTurnAnim"]');
          const themeEl = document.querySelector("#theme");
          return swEl && swEl.checked === true && themeEl && themeEl.options.length > 0;
        });
        const sw = document.querySelector('[data-preference="pageTurnAnim"]');
        ok(sw.checked === true, "pageTurnAnim defaults to checked");
        sw.click();
        ok(localStorage.getItem("pageTurnAnim") === "0", "switch persisted 0");
        sw.click();
        ok(localStorage.getItem("pageTurnAnim") === "1", "switch persisted 1");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/reading/a_long_para":
                html = (STATIC / "article.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep + "</head>").replace("</body>", check_article + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route == "/settings/appearance":
                html = (STATIC / "settings.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep + "</head>").replace("</body>", check_settings + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                body = file.read_bytes()
                ctype = "text/css" if file.suffix == ".css" else "application/javascript"
            elif route == "/api/reading/a_long_para":
                body = json.dumps(payload).encode()
                ctype = "application/json"
            elif route == "/api/classics/book_je/chapters":
                body = json.dumps([{"chapterIndex": 1, "title": "Ch 1", "wordCount": 500, "completedAt": 0}]).encode()
                ctype = "application/json"
            elif route == "/api/classics/book_je/progress":
                body = json.dumps({"last_chapter_index": 1, "last_sentence_index": 0, "completed_chapters": []}).encode()
                ctype = "application/json"
            elif route == "/api/reading/a_long_para/summary":
                body = json.dumps({"saved_word_count": 0, "saved_sentence_count": 0, "saved_words": [], "recommended_words": []}).encode()
                ctype = "application/json"
            elif route == "/api/vocab" or route == "/api/sentences":
                body = b"[]"
                ctype = "application/json"
            elif route == "/api/language":
                body = b'{"native":"zh-CN","ui":"zh-CN","nativeOptions":{},"uiOptions":{}}'
                ctype = "application/json"
            elif route == "/api/sidebar":
                body = b'{"recent":[]}'
                ctype = "application/json"
            elif route == "/api/settings":
                body = b'{"providers":{},"activeProvider":"deepseek"}'
                ctype = "application/json"
            elif route == "/api/tts/status":
                body = b'{"status":"missing"}'
                ctype = "application/json"
            else:
                body = b"{}"
                ctype = "application/json"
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
        _run_chrome_page(tmp_path, "long_article", base, "/reading/a_long_para", 1360, 900)
        _run_chrome_page(tmp_path, "settings_anim", base, "/settings/appearance", 1280, 900)
    finally:
        httpd.shutdown()


@pytest.mark.skipif(not CHROME, reason="Chrome/Edge headless browser not found")
def test_structure_dialog_and_article_drawer_browser(tmp_path):
    summary = [
        {
            "id": "holes_test",
            "title": "Holes",
            "author": "Louis Sachar",
            "description": "",
            "totalChapters": 5,
            "bodyChapters": 2,
            "frontmatterChapters": 1,
            "backmatterChapters": 1,
            "completedChapters": 1,
            "completedBodyChapters": 1,
            "hasProgress": True,
            "resumeChapter": 3,
            "isBuiltin": False,
            "sourceHash": "deadbeef1234",
            "structure": {"mode": "auto", "bodyStartChapter": 3, "bodyStartPage": 1, "wordsPerPage": 250},
            "meta": {},
        }
    ]
    chapters = [
        {"chapterIndex": 1, "title": "Copyright", "displayTitle": "Copyright", "section": "frontmatter", "bodyIndex": None, "wordCount": 50, "completedAt": 0, "pageStart": "", "pageEnd": "", "pageSource": "none", "customPageStart": "", "articleId": "h1"},
        {"chapterIndex": 2, "title": "Contents", "displayTitle": "Contents", "section": "hidden", "bodyIndex": None, "wordCount": 40, "completedAt": 0, "pageStart": "", "pageEnd": "", "pageSource": "none", "customPageStart": "", "articleId": "h2"},
        {"chapterIndex": 3, "title": "Chapter 1", "displayTitle": "Chapter 1", "section": "body", "bodyIndex": 1, "wordCount": 300, "completedAt": 1700000000, "pageStart": "3", "pageEnd": "5", "pageSource": "manual", "customPageStart": "3", "articleId": "h3"},
        {"chapterIndex": 4, "title": "Chapter 2", "displayTitle": "Chapter 2", "section": "body", "bodyIndex": 2, "wordCount": 300, "completedAt": 0, "pageStart": "6", "pageEnd": "7", "pageSource": "estimated", "customPageStart": "", "articleId": "h4"},
        {"chapterIndex": 5, "title": "About Author", "displayTitle": "About Author", "section": "backmatter", "bodyIndex": None, "wordCount": 80, "completedAt": 0, "pageStart": "", "pageEnd": "", "pageSource": "none", "customPageStart": "", "articleId": "h5"},
    ]
    reading_payload = {
        "id": "h3",
        "article_id": "h3",
        "section": "classic",
        "bookId": "holes_test",
        "chapterIndex": 3,
        "title": "Chapter 1",
        "displayTitle": "Chapter 1",
        "chapterSection": "body",
        "bodyIndex": 1,
        "pageStart": "3",
        "pageEnd": "5",
        "pageSource": "manual",
        "content_status": "enriched",
        "translation_language": "zh-CN",
        "cues": [
            {"i": 0, "p": 0, "text": "There is no lake at Camp Green Lake.", "zh": "绿湖营地没有湖。"},
        ],
        "progress": {"sentence_index": 0, "completed": True},
        "classicBook": {
            "id": "holes_test",
            "title": "Holes",
            "author": "Louis Sachar",
            "chapterIndex": 3,
            "totalChapters": 5,
            "bodyChapters": 2,
            "completedBodyChapters": 1,
            "chapterSection": "body",
            "bodyIndex": 1,
            "displayTitle": "Chapter 1",
            "pageStart": "3",
            "pageEnd": "5",
            "pageSource": "manual",
            "chapters": chapters,
        },
    }
    saved_posts = []

    prep_reading = """
    <script>
    window.errors = [];
    window.addEventListener("error", e => window.errors.push(e.message));
    window.addEventListener("unhandledrejection", e => window.errors.push(String(e.reason)));
    </script>
    """
    check_reading = """
    <output id="upgrade-test"></output>
    <script>
    (async () => {
      const out = document.getElementById("upgrade-test");
      const ok = (cond, msg) => { if (!cond) throw new Error(msg); };
      try {
        for (let i = 0; i < 60 && !document.querySelector('[data-edit-structure]'); i++) {
          await new Promise(r => setTimeout(r, 50));
        }
        const editBtn = document.querySelector('[data-edit-structure]');
        ok(!!editBtn, "structure edit button rendered");
        const frontGroup = document.querySelector(".chapter-group-front");
        const backGroup = document.querySelector(".chapter-group-back");
        ok(frontGroup && !frontGroup.open, "frontmatter details collapsed by default");
        ok(backGroup && !backGroup.open, "backmatter details collapsed by default");
        const bodyRows = [...document.querySelectorAll("#bookDetail > .chapter-list .chapter-row")];
        ok(bodyRows.length === 2, "main chapter list shows only body chapters (got " + bodyRows.length + ")");
        ok(bodyRows[0].querySelector(".chapter-page-badge")?.textContent?.includes("P.3–5"), "page badge shows P.3–5");

        editBtn.click();
        await new Promise(r => setTimeout(r, 80));
        const dialog = document.querySelector(".book-structure-dialog");
        ok(dialog && dialog.open, "structure dialog opened");
        const setStartBtns = [...dialog.querySelectorAll("[data-set-body-start]")];
        ok(setStartBtns.length >= 4, "per-row set body start button rendered");
        setStartBtns[3].click();
        await new Promise(r => setTimeout(r, 40));
        dialog.querySelector("#structSave").click();
        await new Promise(r => setTimeout(r, 120));
        ok(!document.querySelector(".book-structure-dialog[open]"), "structure dialog closed after save");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """
    check_article = """
    <output id="upgrade-test"></output>
    <script>
    (async () => {
      const out = document.getElementById("upgrade-test");
      const ok = (cond, msg) => { if (!cond) throw new Error(msg); };
      try {
        for (let i = 0; i < 60 && !document.getElementById("chapterDrawerList")?.children.length; i++) {
          await new Promise(r => setTimeout(r, 50));
        }
        const hint = document.getElementById("bookPageHint");
        ok(hint && !hint.hidden && hint.textContent.includes("P.3"), "bookPageHint shows P.3");
        const prog = document.getElementById("chapterDrawerMeta")?.textContent || "";
        ok(prog.includes("正文已读 1 / 2 章"), "drawer header shows body chapter progress: " + prog);
        const groups = [...document.querySelectorAll("#chapterDrawerList .article-toc-group")].map(el => el.textContent);
        ok(groups.includes("前言") && groups.includes("正文") && groups.includes("附录与后记"), "drawer has grouped headings");
        const drawerItems = [...document.querySelectorAll("#chapterDrawerList .article-toc-row")];
        ok(!drawerItems.some(el => el.textContent.includes("Contents")), "hidden TOC chapter excluded from drawer");
        const prevBtn = document.querySelector("#chapterNav [data-chapter]");
        ok(prevBtn && prevBtn.dataset.chapter === "1", "prev skips hidden chapter 2 to chapter 1");
        ok(!window.errors.length, window.errors.join("; "));
        out.textContent = "PASS";
      } catch (e) { out.textContent = "FAIL: " + (e.stack || e.message); }
    })();
    </script>
    """

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body_raw = self.rfile.read(length)
            saved_posts.append(json.loads(body_raw.decode("utf-8")))
            resp = json.dumps({
                "structure": summary[0]["structure"],
                "chapters": chapters,
                "bodyChapters": 2,
                "frontmatterChapters": 1,
                "backmatterChapters": 1,
                "completedBodyChapters": 1,
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/reading":
                html = (STATIC / "reading.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep_reading + "</head>").replace("</body>", check_reading + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route == "/reading/h3":
                html = (STATIC / "article.html").read_text(encoding="utf-8")
                body = html.replace("</head>", prep_reading + "</head>").replace("</body>", check_article + "</body>").encode()
                ctype = "text/html; charset=utf-8"
            elif route.startswith("/static/"):
                file = STATIC / route.removeprefix("/static/")
                body = file.read_bytes()
                ctype = "text/css" if file.suffix == ".css" else "application/javascript"
            elif route == "/api/classics":
                body = json.dumps(summary).encode()
                ctype = "application/json"
            elif route == "/api/classics/holes_test/chapters":
                body = json.dumps(chapters).encode()
                ctype = "application/json"
            elif route == "/api/classics/holes_test/progress":
                body = json.dumps({"last_chapter_index": 3, "last_sentence_index": 0, "completed_chapters": [3]}).encode()
                ctype = "application/json"
            elif route == "/api/reading/h3":
                body = json.dumps(reading_payload).encode()
                ctype = "application/json"
            elif route == "/api/reading/h3/summary":
                body = json.dumps({"saved_word_count": 0, "saved_sentence_count": 0, "saved_words": [], "recommended_words": []}).encode()
                ctype = "application/json"
            elif route in ("/api/vocab", "/api/sentences"):
                body = b"[]"
                ctype = "application/json"
            elif route == "/api/periodicals":
                body = b'{"categories":[],"periodicals":[]}'
                ctype = "application/json"
            elif route == "/api/settings":
                body = b'{"providers":{},"activeProvider":"deepseek"}'
                ctype = "application/json"
            elif route == "/api/sidebar":
                body = b'{"recent":[]}'
                ctype = "application/json"
            elif route == "/api/language":
                body = b'{"native":"zh-CN","ui":"zh-CN","nativeOptions":{},"uiOptions":{}}'
                ctype = "application/json"
            elif route == "/api/tts/status":
                body = b'{"status":"missing"}'
                ctype = "application/json"
            else:
                body = b"{}"
                ctype = "application/json"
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
        _run_chrome_page(tmp_path, "holes_reading", base, "/reading?tab=classics&book=holes_test", 1280, 900)
        assert len(saved_posts) == 1
        assert saved_posts[0]["bodyStartPage"] == 1
        assert saved_posts[0]["wordsPerPage"] == 250
        assert [ch["section"] for ch in saved_posts[0]["chapters"]] == [
            "frontmatter", "hidden", "frontmatter", "body", "backmatter"
        ]
        _run_chrome_page(tmp_path, "holes_article", base, "/reading/h3", 1280, 900)
    finally:
        httpd.shutdown()
