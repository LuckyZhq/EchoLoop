"""Behavior regressions for reader activity, restore, speech, and job cleanup."""
import json
import subprocess
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from echoloop import classics, plan, reading
from test_knowledge_frontend import CHROME
from test_mdx_frontend import NODE
from test_modern_reader import ARTICLE_ID, _ports, live_reader


CDP_DRIVER = r'''
const fs = require('node:fs');
const {spawn} = require('node:child_process');
const [chrome, port, profile, base, mode, activityPath, progressPath] = process.argv.slice(1);
const articleId = 'a123456789abc';
const browser = spawn(chrome, ['--headless=new', '--disable-gpu', `--remote-debugging-port=${port}`,
  `--user-data-dir=${profile}`, '--window-size=390,844', 'about:blank'], {stdio: 'ignore'});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function records(path) {
  if (!fs.existsSync(path)) return [];
  return fs.readFileSync(path, 'utf8').trim().split('\n').filter(Boolean).map(line => JSON.parse(line));
}

(async () => {
  let tab;
  for (let attempt = 0; attempt < 100; attempt++) {
    try {
      const tabs = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      tab = tabs.find(item => item.type === 'page');
      if (tab) break;
    } catch {}
    await sleep(100);
  }
  if (!tab) throw new Error('no Chrome page target');
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let sequence = 0;
  const pending = new Map();
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    const waiter = pending.get(message.id);
    if (!waiter) return;
    pending.delete(message.id);
    if (message.error) waiter.reject(new Error(message.error.message));
    else waiter.resolve(message.result);
  };
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, {resolve, reject});
    ws.send(JSON.stringify({id, method, params}));
  });
  const evaluate = async expression => {
    const result = await call('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text || 'evaluate failed');
    return result.result.value;
  };
  const wait = async (expression, timeout = 12000) => {
    const started = Date.now();
    while (Date.now() - started < timeout) {
      try { if (await evaluate(expression)) return; } catch {}
      await sleep(80);
    }
    throw new Error(`timeout: ${expression}\n${await evaluate('document.body.innerText.slice(0,800)')}`);
  };
  const check = (value, label) => { if (!value) throw new Error(`FAIL ${label}`); };
  const install = source => call('Page.addScriptToEvaluateOnNewDocument', {source});
  const reader = `${base}/#/reader/${articleId}`;
  const openReader = async suffix => {
    await call('Page.navigate', {url: reader + (suffix || '')});
    await wait(`document.querySelectorAll('.reader-sentence[data-cue]').length > 10`);
  };
  const clickText = text => evaluate(
    `[...document.querySelectorAll('.reader-toolbar button')].find(b => b.textContent.trim() === ${JSON.stringify(text)}).click()`
  );
  const selected = () => evaluate(`Number(document.querySelector('.reader-sentence.is-selected')?.dataset.cue)`);

  await call('Page.enable');
  await call('Runtime.enable');

  if (mode === 'scroll') {
    await install(`
      try {
        localStorage.setItem('readingPaged', '0');
        localStorage.setItem('reader:last:${articleId}', JSON.stringify({sentence: 7, at: Date.now()}));
      } catch {}
    `);
    await openReader('?s=9');
    await wait(`document.querySelector('.reader-sentence.is-selected')?.dataset.cue === '9'`);
    const deepLinkY = await evaluate('scrollY');
    const deepLinkBox = await evaluate(`(() => {
      const rect = document.getElementById('s9').getBoundingClientRect();
      return {top: rect.top, bottom: rect.bottom, height: innerHeight};
    })()`);
    check(deepLinkY > 20, 'deep link scrolled in scroll mode');
    check(deepLinkBox.top < deepLinkBox.height && deepLinkBox.bottom > 0, 'deep link cue visible');

    await evaluate(`location.hash = '#/reading'`);
    await wait(`Boolean(document.querySelector('[data-testid="reading-library"]'))`);
    await evaluate(`localStorage.setItem('reader:last:${articleId}', JSON.stringify({sentence: 7, at: Date.now()}))`);
    await evaluate(`location.hash = '#/reader/${articleId}'`);
    await wait(`document.querySelectorAll('.reader-sentence[data-cue]').length > 0`);
    const reentryPaged = await evaluate(`localStorage.getItem('readingPaged')`);
    check(reentryPaged === '0', 'scroll preference persisted on re-entry: ' + reentryPaged);
    await wait(`document.querySelector('.reader-sentence.is-selected')?.dataset.cue === '7'`);
    check((await evaluate('scrollY')) > 20, 'bookmark scrolled in scroll mode');

    await clickText('书页');
    await wait(`Boolean(document.querySelector('.reader-paper.is-paged'))`);
    await wait(`document.querySelector('.reader-sentence.is-selected')?.dataset.cue === '7'`);
    const firstPage = await evaluate(`Number(document.querySelector('.reader-page-select select').value)`);
    const pageStart = await selected();
    await evaluate(`document.querySelector('.reader-page-select').parentElement.querySelector('button[aria-label="下一页"]').click()`);
    await wait(`Number(document.querySelector('.reader-page-select select').value) === ${firstPage + 1}`);
    const secondPage = firstPage + 1;
    const secondPageStart = await selected();

    await clickText('滚动');
    await wait(`!document.querySelector('.reader-paper.is-paged')`);
    await wait(`Number(document.querySelector('.reader-sentence.is-selected')?.dataset.cue) === ${secondPageStart}`);
    check(pageStart !== secondPageStart, 'paged navigation moved selection');

    await sleep(150);
    await evaluate('window.scrollTo(0, document.documentElement.scrollHeight)');
    await wait(`Number(document.querySelector('.reader-sentence.is-selected')?.dataset.cue) > ${secondPageStart + 2}`);
    const scrolledCue = await selected();

    await clickText('书页');
    await wait(`Boolean(document.querySelector('.reader-paper.is-paged'))`);
    await wait(`Number(document.querySelector('.reader-sentence.is-selected')?.dataset.cue) === ${scrolledCue}`);
    const restoredPage = await evaluate(`Number(document.querySelector('.reader-page-select select').value)`);
    check(restoredPage > secondPage, 'scroll position anchored to its page');
  }

  if (mode === 'progress') {
    await install(`
      try {
        localStorage.setItem('readingPaged', '0');
        localStorage.setItem('reader:last:${articleId}', JSON.stringify({sentence: 2, at: 1}));
      } catch {}
    `);
    await openReader('');
    await wait(`document.querySelector('.reader-sentence.is-selected')?.dataset.cue === '9'`);
    check(records(progressPath).every(item => item.last_sentence_index !== 0), 'initial zero not saved');
    await sleep(2200);
    await evaluate(`document.querySelector('.reader-sentence[data-cue="12"]').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}))`);
    await wait(`document.querySelector('.reader-sentence.is-selected')?.dataset.cue === '12'`);
    await evaluate(`location.hash = '#/reading'`);
    await wait(`Boolean(document.querySelector('[data-testid="reading-library"]'))`);
    await sleep(1200);
    const progress = records(progressPath);
    check(progress.some(item => item.last_sentence_index === 12), 'debounced book progress flushed on SPA unmount');
    const activity = records(activityPath);
    const seconds = activity.filter(item => item.kind === 'read').reduce((sum, item) => sum + item.amount, 0);
    check(seconds >= 1, 'reading activity flushed on SPA unmount');
  }

  if (mode === 'visibility') {
    await install(`try { localStorage.setItem('readingPaged', '0'); } catch {}`);
    await openReader('');
    await wait(`document.querySelectorAll('.reader-sentence[data-cue]').length > 10`);
    await sleep(2200);
    check(records(activityPath).length === 0, 'activity waits for a flush point');
    await evaluate(`window.__realNow = Date.now; window.__idleOffset = 300000; Date.now = () => window.__realNow() + window.__idleOffset`);
    await evaluate(`Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'}); document.dispatchEvent(new Event('visibilitychange'))`);
    await sleep(700);
    const sent = records(activityPath).filter(item => item.kind === 'read');
    const seconds = sent.reduce((sum, item) => sum + item.amount, 0);
    check(sent.length > 0 && seconds >= 1 && seconds <= 120, 'reading activity flushed and idle-capped when hidden');
  }

  if (mode === 'speech') {
    await install(`
      try { localStorage.setItem('readingPaged', '0'); localStorage.setItem('ttsEngine', 'neural'); localStorage.setItem('voice', 'us'); } catch {}
      window.__tts = {audio: [], spoken: 0, rejects: []};
      window.Audio = class {
        constructor(src) { this.src = src; this.paused = false; this.loaded = 0; window.__tts.audio.push(this); }
        play() { return new Promise((resolve, reject) => window.__tts.rejects.push(reject)); }
        pause() { this.paused = true; }
        load() { this.loaded += 1; }
        removeAttribute(name) { if (name === 'src') this.src = ''; }
      };
      window.speechSynthesis.cancel = () => {};
      window.speechSynthesis.speak = utterance => {
        window.__tts.spoken += 1;
        window.__tts.last = utterance;
      };
    `);
    await openReader('');
    await evaluate(`document.querySelector('.reader-sentence[data-cue="1"] [aria-label="朗读本句"]').click()`);
    await wait('window.__tts.audio.length === 1');
    await evaluate(`window.__tts.audio[0].onerror(new Event('error')); window.__tts.rejects[0](new Error('play failed'))`);
    await sleep(150);
    check((await evaluate('window.__tts.spoken')) === 1, 'single speech fallback');

    await clickText('朗读');
    await wait(`[...document.querySelectorAll('.reader-toolbar button')].some(b => b.textContent.trim() === '停止')`);
    await wait('window.__tts.audio.length === 2');
    await clickText('停止');
    await wait(`[...document.querySelectorAll('.reader-toolbar button')].some(b => b.textContent.trim() === '朗读')`);
    const released = await evaluate(`(() => { const a = window.__tts.audio[1]; return {paused: a.paused, src: a.src, loaded: a.loaded, onerror: a.onerror}; })()`);
    check(released.paused && released.src === '' && released.loaded > 0 && released.onerror === null, 'audio released on stop');
    const spoken = await evaluate('window.__tts.spoken');
    await evaluate(`window.__tts.audio[1].onerror?.(new Event('error')); window.__tts.audio[1].onended?.()`);
    await sleep(150);
    check((await evaluate('window.__tts.spoken')) === spoken, 'stale callbacks ignored after stop');
  }

  if (mode === 'retranslate') {
    await install(`
      try { localStorage.setItem('readingPaged', '0'); } catch {}
      window.__events = [];
      window.__articleFetches = 0;
      window.__retranslateResponses = [];
      const originalFetch = window.fetch.bind(window);
      window.fetch = (input, init) => {
        const url = typeof input === 'string' ? input : input.url;
        if (url.includes('/api/reading/${articleId}') && !url.includes('/progress') && !url.includes('/retranslate')) window.__articleFetches += 1;
        if (url.includes('/retranslate')) {
          return originalFetch(input, init).then(response => {
            window.__retranslateResponses.push(response.status);
            return response;
          });
        }
        return originalFetch(input, init);
      };
      window.EventSource = class {
        constructor(url) { this.url = url; this.readyState = 0; this.closed = false; window.__events.push(this); }
        close() { this.closed = true; this.readyState = 2; }
      };
    `);
    await openReader('');
    await clickText('重译');
    await wait(`[...document.querySelectorAll('[role="dialog"] button')].some(b => b.textContent.trim() === '开始重译')`);
    await evaluate(`[...document.querySelectorAll('[role="dialog"] button')].find(b => b.textContent.trim() === '开始重译').click()`);
    try {
      await wait('window.__events.length === 1', 6000);
    } catch (error) {
      throw new Error(error.message + ' ES ' + JSON.stringify(await evaluate(`({events: window.__events.length, fake: window.EventSource.name, responses: window.__retranslateResponses, notice: document.body.innerText.includes('重新翻译失败')})`)));
    }
    await evaluate(`location.hash = '#/reading'`);
    await wait(`Boolean(document.querySelector('[data-testid="reading-library"]'))`);
    await sleep(300);
    check(await evaluate('window.__events[0].closed'), 'job stream closed on unmount');
    const before = await evaluate('window.__articleFetches');
    await evaluate(`window.__events[0].onmessage?.({data: JSON.stringify({stage: 'done'})})`);
    await sleep(500);
    check((await evaluate('window.__articleFetches')) === before, 'stale job completion ignored');

    await evaluate(`location.hash = '#/reader/${articleId}'`);
    await wait(`document.querySelectorAll('.reader-sentence[data-cue]').length > 10`);
    await clickText('重译');
    await evaluate(`location.hash = '#/reading'`);
    await wait(`Boolean(document.querySelector('[data-testid="reading-library"]'))`);
    await sleep(1200);
    check((await evaluate('window.__events.length')) === 1, 'unmounted POST does not open a stream');
  }

  console.log('PASS ' + mode);
  ws.close();
  browser.kill();
})().catch(error => { console.error(error.stack || String(error)); process.exit(1); });
'''


@pytest.fixture
def reader_probe(live_reader, tmp_path, monkeypatch):
    state = {"progress": None}
    activity_file = tmp_path / "activity.jsonl"
    progress_file = tmp_path / "book-progress.jsonl"

    def append(path, item):
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    def book_progress(book_id):
        return state["progress"]

    def update_book_progress(book_id, updates):
        append(progress_file, {"book_id": book_id, **updates})
        current = state["progress"] or {
            "last_chapter_index": 0, "last_sentence_index": 0, "completed_chapters": [],
        }
        merged = {**current, **updates}
        return merged

    def log_activity(kind, amount=1, now=None):
        append(activity_file, {"kind": kind, "amount": amount})
        return {}

    def retranslate(pipeline, article_id):
        time.sleep(0.6)
        return SimpleNamespace(to_json=lambda: {"id": "job-retranslate"})

    monkeypatch.setattr(classics, "book_progress", book_progress)
    monkeypatch.setattr(classics, "update_book_progress", update_book_progress)
    monkeypatch.setattr(plan, "log_activity", log_activity)
    monkeypatch.setattr(reading, "retranslate_article", retranslate)
    return SimpleNamespace(
        url=live_reader,
        state=state,
        activity_file=activity_file,
        progress_file=progress_file,
    )


def _run(probe, mode, tmp_path):
    profile = tmp_path / f"reader-regression-{mode}"
    result = subprocess.run(
        [NODE, "-e", CDP_DRIVER, CHROME, str(_ports()), str(profile), f"{probe.url}/modern",
         mode, str(probe.activity_file), str(probe.progress_file)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert f"PASS {mode}" in result.stdout


def test_scroll_deep_link_bookmark_and_mode_switch(reader_probe, tmp_path):
    _run(reader_probe, "scroll", tmp_path)


def test_server_progress_wins_and_debounced_save_flushes(reader_probe, tmp_path):
    reader_probe.state["progress"] = {
        "last_chapter_index": 0, "last_sentence_index": 9, "completed_chapters": [],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _run(reader_probe, "progress", tmp_path)
    saved = [json.loads(line) for line in reader_probe.progress_file.read_text(encoding="utf-8").splitlines()]
    assert saved[-1]["last_sentence_index"] == 12


def test_reading_activity_flushes_when_hidden(reader_probe, tmp_path):
    _run(reader_probe, "visibility", tmp_path)
    saved = [json.loads(line) for line in reader_probe.activity_file.read_text(encoding="utf-8").splitlines()]
    assert saved and saved[0]["kind"] == "read" and saved[0]["amount"] >= 1


def test_speech_fallback_and_audio_lifecycle(reader_probe, tmp_path):
    _run(reader_probe, "speech", tmp_path)


def test_retranslate_stream_cleanup(reader_probe, tmp_path):
    _run(reader_probe, "retranslate", tmp_path)
