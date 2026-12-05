"""Browser coverage for the React article reader. Build frontend/ first."""
import base64
import json
import shutil
import socket
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.request import urlopen

import pytest

from echoloop import classics, config, i18n, placement, reading, sentence, server, settings, storage
from echoloop.connected_speech import predictor
from test_knowledge_frontend import CHROME, STATIC
from test_mdx_frontend import NODE


ARTICLE_ID = "a123456789abc"
BOOK_ID = "b123456789abc"


READER_DRIVER = r'''
const {spawn} = require('node:child_process');
const [chrome, port, profile, url] = process.argv.slice(1);
const articleId = 'a123456789abc';
const browser = spawn(chrome, ['--headless=new','--disable-gpu',`--remote-debugging-port=${port}`,
  `--user-data-dir=${profile}`,'about:blank'], {stdio:'ignore'});
const pause = ms => new Promise(r => setTimeout(r,ms));
(async () => {
  let tabs;
  for (let i=0;i<100;i++) { try { tabs=await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); if(tabs.length) break; } catch {} await pause(100); }
  const tab = tabs.find(t => t.type === 'page');
  if (!tab) throw Error('no page target');
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve,reject) => { ws.onopen=resolve; ws.onerror=reject; });
  let seq = 0;
  const pending = new Map();
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    const waiter = pending.get(message.id);
    if (!waiter) return;
    pending.delete(message.id);
    if (message.error) waiter.reject(Error(message.error.message));
    else waiter.resolve(message.result);
  };
  const call = (method, params={}) => new Promise((resolve,reject) => {
    const id = ++seq;
    pending.set(id, {resolve,reject});
    ws.send(JSON.stringify({id,method,params}));
  });
  ws.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Runtime.exceptionThrown') {
      console.error('PAGE EXCEPTION', message.params.exceptionDetails?.text || '', message.params.exceptionDetails?.exception?.description || '');
    }
    if (message.method === 'Runtime.consoleAPICalled' && ['error', 'log'].includes(message.params.type)) {
      console.error('CONSOLE', ...message.params.args.map(arg => arg.value || arg.description || ''));
    }
    if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') {
      console.error('PAGE LOG', message.params.entry.url || '', message.params.entry.text || '');
    }
    if (message.method === 'Network.responseReceived' && message.params.response.status >= 400) {
      console.error('HTTP', message.params.response.status, message.params.response.url);
    }
  });
  const evaluate = async expression => {
    const result = await call('Runtime.evaluate', {expression, awaitPromise:true, returnByValue:true});
    if (result.exceptionDetails) throw Error(result.exceptionDetails.text || 'evaluation failed');
    return result.result.value;
  };
  const wait = async (expression, timeout=12000) => {
    const until = Date.now() + timeout;
    while (Date.now() < until) {
      try { if (await evaluate(expression)) return true; } catch {}
      await pause(100);
    }
    throw Error('timeout: ' + expression);
  };
  const check = (value, message) => { if (!value) throw Error(message); };

  await call('Page.enable');
  await call('Runtime.enable');
  await call('Log.enable');
  await call('Network.enable');
  await call('Page.addScriptToEvaluateOnNewDocument', {source: `
    window.addEventListener('error', event => console.error('WINDOW ERROR', event.message, event.error?.stack || ''));
    window.addEventListener('unhandledrejection', event => console.error('REJECTION', String(event.reason?.stack || event.reason || '')));
  `});
  await call('Emulation.setDeviceMetricsOverride', {width:390,height:844,deviceScaleFactor:1,mobile:true});
  await call('Page.navigate', {url});
  await wait(`document.readyState === 'complete'`);
  await wait(`document.querySelectorAll('.reader-sentence').length >= 3`);
  await wait(`document.querySelector('.reader-pager select')?.options.length > 1`);
  check(Boolean(await evaluate(`document.querySelector('.reader-head h1')?.textContent.trim()`)), 'article title');
  check((await evaluate(`document.querySelectorAll('.reader-page').length`)) === 1, 'reader page');
  check((await evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`)), 'mobile horizontal overflow');
  const firstPage = await evaluate(`document.querySelector('.reader-pager select').value`);
  await evaluate(`document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))`);
  await wait(`document.querySelector('.reader-pager select').value !== '${firstPage}'`);
  await evaluate(`document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}))`);
  await wait(`document.querySelector('.reader-pager select').value === '${firstPage}'`);
  const marksBefore = await evaluate(`document.querySelector('[title="标注模式（M）"]').getAttribute('aria-pressed')`);
  await evaluate(`document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'m',bubbles:true}))`);
  await wait(`document.querySelector('[title="标注模式（M）"]').getAttribute('aria-pressed') !== '${marksBefore}'`);
  await evaluate(`document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'m',bubbles:true}))`);
  await wait(`document.querySelector('[title="标注模式（M）"]').getAttribute('aria-pressed') === '${marksBefore}'`);
  const pageCount = Number(await evaluate(`document.querySelector('.reader-pager select').options.length`));
  const seenImages = new Set();
  for (let index = 0; index < pageCount; index++) {
    await evaluate(`(() => { const select = document.querySelector('.reader-pager select'); select.value = '${index}'; select.dispatchEvent(new Event('change', {bubbles:true})); })()`);
    await pause(80);
    const captions = JSON.parse(await evaluate(`JSON.stringify([...document.querySelectorAll('.reader-figure figcaption')].map(e => e.textContent))`));
    captions.forEach(caption => seenImages.add(caption));
  }
  check(seenImages.has('Fixture image zero') && seenImages.has('Fixture image four'), 'inline images survive pagination: ' + [...seenImages]);
  check((await evaluate(`Boolean(document.querySelector('.reader-page-edge.next'))`)), 'page edge controls');
  await evaluate(`(() => { const select = document.querySelector('.reader-pager select'); select.value = '0'; select.dispatchEvent(new Event('change', {bubbles:true})); })()`);
  await wait(`Boolean(document.querySelector('.reader-sentence[data-cue="0"]'))`);
  await wait(`Boolean(document.querySelector('.reader-lang-notice'))`);
  check((await evaluate(`document.querySelector('.reader-lang-notice')?.textContent.includes('你的母语')`)), 'translation language notice');

  await evaluate(`document.querySelector('[data-mark-key="w:curious"]').click()`);
  await wait(`Boolean(document.querySelector('.word-card'))`);
  check((await evaluate(`document.querySelector('.word-card')?.textContent.includes('好奇的')`)), 'dictionary word card');
  await evaluate(`document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))`);

  await evaluate(`[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === '双语').click()`);
  await wait(`Boolean(document.querySelector('.reader-zh'))`);
  check((await evaluate(`localStorage.getItem('readingZh')`)) === '1', 'bilingual preference persisted');

  await evaluate(`document.querySelector('.reader-sentence[data-cue="0"] [aria-label="收藏这句"]').click()`);
  await wait(`Boolean(document.querySelector('.reader-sentence[data-cue="0"] [aria-label="取消收藏这句"]'))`);

  await evaluate(`document.querySelector('.reader-sentence[data-cue="0"] [aria-label="单句精讲"]').click()`);
  await wait(`Boolean(document.querySelector('.reader-panel .lesson-content'))`);
  check((await evaluate(`document.querySelector('.reader-panel .lesson-content')?.textContent.includes('句子结构')`)), 'lesson content');
  await evaluate(`document.querySelector('[aria-label="关闭精读面板"]').click()`);
  await evaluate(`document.querySelector('.reader-sentence[data-cue="0"] [aria-label="显示本句语流音变"]').click()`);
  await wait(`Boolean(document.querySelector('.reader-sentence[data-cue="0"] .cs-line'))`);
  check((await evaluate(`document.querySelector('.reader-sentence[data-cue="0"] .cs-line')?.textContent.includes('curious student')`)), 'on-demand connected speech');

  await evaluate(`(() => {
    const sentence = document.querySelector('.reader-sentence[data-cue="0"]');
    const words = [...sentence.querySelectorAll('.reader-word')];
    const range = document.createRange();
    range.setStart(words[0].firstChild, 0);
    range.setEnd(words[2].firstChild, words[2].textContent.length);
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    document.dispatchEvent(new PointerEvent('pointerup', {bubbles:true}));
  })()`);
  await wait(`Boolean(document.querySelector('.reader-hl-toolbar'))`);
  await evaluate(`document.querySelector('.reader-hl-toolbar [aria-label^="薄荷绿"]').click()`);
  await wait(`Boolean(document.querySelector('.reader-highlight.hl-green'))`);

  const before = Number(await evaluate(`localStorage.getItem('reader:last:${articleId}') ? JSON.parse(localStorage.getItem('reader:last:${articleId}')).sentence : -1`));
  await evaluate(`document.querySelector('[aria-label="下一页"]').click()`);
  await wait(`(() => { const raw = localStorage.getItem('reader:last:${articleId}'); return raw && JSON.parse(raw).sentence > ${before}; })()`);
  const bookmarked = Number(await evaluate(`JSON.parse(localStorage.getItem('reader:last:${articleId}')).sentence`));
  await call('Page.reload');
  await wait(`document.querySelectorAll('.reader-sentence').length >= 1`);
  await wait(`Boolean(document.querySelector('.reader-sentence.is-selected[data-cue="${bookmarked}"]'))`);

  await call('Page.navigate', {url:url + '?s=9'});
  await wait(`document.querySelectorAll('.reader-sentence').length >= 1`);
  await wait(`Boolean(document.querySelector('.reader-sentence.is-selected[data-cue="9"]'))`);
  await evaluate(`document.querySelector('[aria-label="放大字号"]').click()`);
  await pause(600);
  check(await evaluate(`Boolean(document.querySelector('.reader-sentence[data-cue="9"]'))`), 'font re-pagination keeps position');

  await evaluate(`[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === '目录').click()`);
  await wait(`[...document.querySelectorAll('.reader-chapter-title')].some(e => e.textContent.includes('Chapter Two'))`);
  check((await evaluate(`document.querySelectorAll('.reader-chapters button').length`)) === 2, 'chapter drawer links');
  await evaluate(`document.querySelector('[aria-label="关闭目录"]').click()`);

  await evaluate(`[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === '小结').click()`);
  await wait(`document.body.innerText.includes('接下来值得学')`);
  await evaluate(`[...document.querySelectorAll('[role="dialog"] button')].find(b => b.textContent.trim() === '标记已读').click()`);
  await wait(`document.body.innerText.includes('已标记本篇读完') || [...document.querySelectorAll('[role="dialog"] button')].some(b => b.textContent.trim() === '已标记已读')`);
  await evaluate(`[...document.querySelectorAll('[role="dialog"] button')].find(b => b.textContent.trim() === '关闭').click()`);
  await wait(`!document.body.innerText.includes('接下来值得学')`);

  await evaluate(`[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === '目录').click()`);
  await wait(`[...document.querySelectorAll('.reader-chapter-meta')].some(e => e.textContent.includes('已读'))`);
  await evaluate(`document.querySelector('[aria-label="关闭目录"]').click()`);

  await evaluate(`[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === '重译').click()`);
  await wait(`document.body.innerText.includes('重新翻译这篇文章？')`);
  await evaluate(`[...document.querySelectorAll('[role="dialog"] button')].find(b => b.textContent.trim() === '取消').click()`);
  await wait(`!document.body.innerText.includes('重新翻译这篇文章？')`);

  await evaluate(`[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === '滚动').click()`);
  await wait(`!document.querySelector('.reader-paper.is-paged')`);
  check((await evaluate(`document.querySelectorAll('.reader-sentence').length`)) === 30, 'scroll mode renders all sentences');
  check(await evaluate(`Boolean(document.querySelector('.reader-chapter-nav'))`), 'chapter navigation');
  check((await evaluate(`document.querySelector('.reader-chapter-nav')?.textContent.includes('下一章')`)), 'next chapter action');
  check((await evaluate(`document.querySelector('.reader-complete')?.textContent.includes('已标记已读')`)), 'scroll completion state');

  const readerBase = url.split('/reader/')[0] + '/reader/';
  await call('Page.navigate', {url: readerBase + 'a000000000000'});
  await wait(`Boolean(document.querySelector('.reader-page [role="alert"]'))`);
  check((await evaluate(`document.querySelector('.reader-page [role="alert"]')?.textContent.includes('重试')`)), 'failed article retry');
  await call('Page.navigate', {url: readerBase + 'a123456789abe'});
  await wait(`document.body.innerText.includes('这篇文章还没有可阅读的正文')`);
  await call('Page.navigate', {url: readerBase + 'a123456789abf'});
  await wait(`Boolean(document.querySelector('.reader-recovery-form'))`);
  check((await evaluate(`document.querySelector('.reader-recovery-form')?.textContent.includes('粘贴本篇原文')`)), 'failed article manual recovery');
  check((await evaluate(`document.querySelector('.reader-page [role="alert"]')?.textContent.includes('原文获取失败')`)), 'failed article reason');

  console.log('PASS');
  ws.close();
  browser.kill();
})().catch(async error => {
  try {
    console.error(error.stack || error.message || String(error));
    console.error(await evaluate(`location.href + "\n" + document.body.innerText.slice(0,1200)`));
  } catch {}
  browser.kill();
  process.exit(1);
});
'''


ENRICHMENT_DRIVER = r'''
const fs = require('fs');
const { spawn } = require('child_process');
const [chrome, port, profile, url, sentinel] = process.argv.slice(1);
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
(async () => {
  const browser = spawn(chrome, ['--headless=new', '--remote-debugging-port=' + port, '--user-data-dir=' + profile,
    '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--disable-sync', '--disable-background-networking', 'about:blank'], { stdio: 'ignore' });
  try {
    let targets = [];
    for (let attempt = 0; attempt < 80; attempt++) {
      try {
        targets = await fetch('http://127.0.0.1:' + port + '/json').then(r => r.json());
        if (targets.some(item => item.type === 'page')) break;
      } catch {}
      await sleep(100);
    }
    const page = targets.find(item => item.type === 'page');
    if (!page) throw new Error('no chrome page target');
    const ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
    await sleep(100);
    let sequence = 0;
    const pending = new Map();
    ws.onmessage = event => {
      const message = JSON.parse(event.data);
      if (!message.id || !pending.has(message.id)) return;
      const { resolve, reject } = pending.get(message.id);
      pending.delete(message.id);
      message.error ? reject(new Error(message.error.message)) : resolve(message.result);
    };
    const call = (method, params = {}) => new Promise((resolve, reject) => {
      const id = ++sequence;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
    const evaluate = async expression => {
      const result = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || 'evaluate failed');
      return result.result.value;
    };
    const wait = async (expression, timeout = 10000) => {
      const started = Date.now();
      while (Date.now() - started < timeout) {
        try { if (await evaluate(expression)) return; } catch {}
        await sleep(80);
      }
      throw new Error('timeout: ' + expression + '\n' + await evaluate('document.body.innerText.slice(0,800)'));
    };
    const check = (value, label) => { if (!value) throw new Error('FAIL ' + label); };

    await call('Page.enable');
    await call('Runtime.enable');
    await call('Page.navigate', { url });
    await wait(`document.readyState === 'complete'`);
    await wait(`Boolean(document.querySelector('.reader-enriching'))`);
    fs.writeFileSync(sentinel, 'ready');
    await wait(`document.querySelector('.reader-pager select')?.options.length > 1`, 20000);
    check(Boolean(await evaluate(`document.querySelector('.reader-head h1')?.textContent.trim()`)), 'article title after enrichment');
    check((await evaluate(`document.querySelector('.reader-head')?.textContent`)).includes('420 词'), 'article cues after enrichment');
    check(!(await evaluate(`Boolean(document.querySelector('.reader-enriching'))`)), 'enriching notice cleared');
    console.log('PASS');
    ws.close();
  } finally {
    browser.kill();
  }
})().catch(error => { console.error(error.stack || String(error)); process.exit(1); });
'''


def _ports():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _cue(index: int, paragraph: int, text: str, zh: str, marks=None, notes=None) -> dict:
    return {
        "i": index,
        "p": paragraph,
        "text": text,
        "zh": zh,
        "marks": marks or [],
        "notes": notes or {},
        "gl": {},
        "seg": [],
    }


def _image(label: str) -> str:
    svg = (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='320' height='120'>"
        f"<rect width='320' height='120' fill='#e8dfcc'/>"
        f"<text x='20' y='70' font-size='20'>{label}</text></svg>"
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _article() -> dict:
    first = "The curious student picked up a worn notebook and began to read it slowly."
    cues = [_cue(
        0,
        0,
        first,
        "那个好奇的学生拿起一本破旧的笔记本，开始慢慢读。",
        marks=[
            {"s": first.index("curious"), "e": first.index("curious") + len("curious"), "type": "word", "key": "w:curious"},
            {"s": first.index("picked up"), "e": first.index("picked up") + len("picked up"), "type": "phrase", "key": "p:picked up"},
        ],
        notes={
            "w:curious": {
                "type": "word", "en": "curious", "zh": "好奇的", "phonetic": "ˈkjʊəriəs",
                "rank": 5000, "cet6": True, "tags": ["cet6", "六级", "考研", "雅思", "托福"],
            },
            "p:picked up": {"type": "phrase", "en": "picked up", "zh": "拿起；拾起"},
        },
    )]
    for index in range(1, 30):
        paragraph = index // 3
        text = f"This is fixture sentence number {index}, with enough ordinary words to form a readable line."
        cues.append(_cue(index, paragraph, text, f"这是测试用第 {index} 句，包含译文。"))
    paragraphs = [" ".join(cue["text"] for cue in cues if cue["p"] == paragraph) for paragraph in range(10)]
    return {
        "id": ARTICLE_ID,
        "title": "A Curious Morning",
        "source_name": "Fixture Weekly",
        "url": "",
        "created": 1_760_000_000,
        "published_at": "2026-12-05",
        "section": "custom",
        "content_status": "enriched",
        "annotation": 7,
        "lang": "zh-CN",
        "translator": "local",
        "bookId": BOOK_ID,
        "chapterIndex": 0,
        "chapterTitle": "Chapter One",
        "cues": cues,
        "paragraphs": paragraphs,
        "inlineImages": [
            {"url": _image("Image after paragraph zero"), "caption": "Fixture image zero", "afterParagraphIndex": 0},
            {"url": _image("Image after paragraph four"), "caption": "Fixture image four", "afterParagraphIndex": 4},
        ],
    }


def _meta_article() -> dict:
    data = _article()
    return {**data, "content_status": "meta_only", "cues": [], "paragraphs": [], "inlineImages": [], "annotation": 0}


def _empty_article() -> dict:
    data = _article()
    return {
        **data, "id": "a123456789abe", "title": "An Empty Article", "cues": [], "paragraphs": [],
        "inlineImages": [], "annotation": 0, "content_status": "enriched",
    }


def _failed_article() -> dict:
    data = _empty_article()
    return {
        **data, "id": "a123456789abf", "title": "A Failed Article", "section": "periodical",
        "content_status": "failed", "error_reason": "原文获取失败",
    }


class _Dictionary:
    def __init__(self):
        self.lookup = lambda *args, **kwargs: None
        self.has_enabled = lambda: False


@pytest.fixture
def live_reader(tmp_path, monkeypatch):
    if not CHROME or not NODE or not (STATIC / "modern" / "index.html").is_file():
        pytest.skip("Chrome, Node with WebSocket support, and a built frontend are required")
    library = tmp_path / "library"
    library.mkdir()
    articles = tmp_path / "articles"
    monkeypatch.setattr(config, "LIBRARY_DIR", library)
    monkeypatch.setattr(server, "LIBRARY_DIR", library)
    monkeypatch.setattr(server, "RECENT_PATH", library / "recent.json")
    monkeypatch.setattr(placement, "LIBRARY_DIR", library)
    monkeypatch.setattr(placement, "PROFILE_PATH", library / "profile.json")
    monkeypatch.setattr(settings, "SETTINGS_PATH", library / "settings.json")
    monkeypatch.setattr(i18n, "LIBRARY_DIR", library)
    monkeypatch.setattr(i18n, "SETTINGS_PATH", library / "language.json")
    i18n.save({"ui": "zh-CN", "native": "en"})
    monkeypatch.setattr(reading, "ARTICLES_DIR", articles)
    monkeypatch.setattr(storage, "CONNECTED_SPEECH_CACHE_PATH", tmp_path / "connected_speech_cache.sqlite3")

    reading.save_article(_article())
    reading.save_article(_empty_article())
    reading.save_article(_failed_article())
    monkeypatch.setattr(classics, "book_progress", lambda book_id: {
        "last_chapter_index": 0, "last_sentence_index": 0, "completed_chapters": [],
    })
    monkeypatch.setattr(classics, "book_chapters", lambda book_id: [
        {"chapterIndex": 0, "title": "Chapter One", "articleId": ARTICLE_ID, "section": "body"},
        {"chapterIndex": 1, "title": "Chapter Two", "articleId": "a123456789abd", "section": "body"},
    ])
    monkeypatch.setattr(sentence, "analyze", lambda *args, **kwargs: {
        "source": "local",
        "structure": [{"segment": "The curious student", "role": "主语"}, {"segment": "began to read", "role": "谓语"}],
        "vocabulary": [{"word": "curious", "lemma": "curious", "meaning": "好奇的"}],
        "expressions": [{"phrase": "picked up", "explanation": "拿起"}],
        "cached": False,
    })
    monkeypatch.setattr(predictor, "annotate", lambda text, **kwargs: {"text": text, "tokens": [], "links": []})
    app = SimpleNamespace(dic=_Dictionary(), pipeline=None, mdx=SimpleNamespace(has_enabled=lambda: False))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


def test_reader_browser_flow(live_reader, tmp_path):
    chrome_port = _ports()
    profile = tmp_path / "reader-cdp"
    result = subprocess.run(
        [NODE, "-e", READER_DRIVER, CHROME, str(chrome_port), str(profile),
         live_reader + f"/modern/#/reader/{ARTICLE_ID}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout
    with urlopen(live_reader + "/api/sentences") as response:
        saved = json.loads(response.read())
    assert any(item["text"].startswith("The curious student") for item in saved)


def test_reader_enrichment_stream(live_reader, tmp_path):
    reading.save_article(_meta_article())
    chrome_port = _ports()
    profile = tmp_path / "reader-enrichment-cdp"
    sentinel = tmp_path / "reader-enrichment.ready"

    def upgrade():
        deadline = time.time() + 20
        while time.time() < deadline and not sentinel.exists():
            time.sleep(0.05)
        if sentinel.exists():
            reading.save_article(_article())

    thread = threading.Thread(target=upgrade, daemon=True)
    thread.start()
    result = subprocess.run(
        [NODE, "-e", ENRICHMENT_DRIVER, CHROME, str(chrome_port), str(profile),
         live_reader + f"/modern/#/reader/{ARTICLE_ID}", str(sentinel)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    thread.join(3)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout
