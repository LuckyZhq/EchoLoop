"""Browser coverage for the shared dictionary, word card, and sentence-page lookup."""
import socket
import subprocess
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from echoloop import mdx_dictionary, server, settings
from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER
from test_modern_frontend import NODE


SENTENCE = {
    "id": "s1", "text": "The city is a living organism.", "zh": "城市是一个活的有机体。",
    "added": 1_700_000_000, "videoId": "demo", "sentenceIndex": 1, "time": 12,
    "sourceTitle": "A Better City",
}

MDX_HTML = (
    '<div class="ldoce-head" data-mdx-headword="living" data-mdx-phonetic="ˈlɪvɪŋ">'
    '<span class="ldoce-head-word">living</span></div>'
    '<div class="ldoce-sense"><span class="ldoce-def">alive, not dead</span>'
    '<span class="ldoce-cn-def" data-mdx-cn="1">活着的</span></div>'
    '<script>parent.__pwned = 1</script>'
)


class FakeMdx:
    """Two dictionaries, one retryable failure, and a script that must stay inert."""

    def __init__(self):
        self.calls = []
        self.fail_once = {"organism"}

    def has_enabled(self):
        return True

    def lookup(self, word, fallback=None):
        self.calls.append((word, fallback))
        if word in self.fail_once:
            self.fail_once.discard(word)
            raise RuntimeError("mdx backend down")
        if word in ("The", "city"):
            return []
        return [
            mdx_dictionary.MdxEntry("ldoce", "朗文当代英语词典英汉双解词典", word, MDX_HTML),
            mdx_dictionary.MdxEntry("oald", "牛津高阶英汉双解词典", word, MDX_HTML),
        ]


def _serve_dictionary(tmp_path, monkeypatch, mdx=None, vocab=None):
    monkeypatch.setattr(server, "sentences_with_media", lambda: [dict(SENTENCE)])
    monkeypatch.setattr(server, "vocab_with_sources", lambda: list(vocab or []))
    monkeypatch.setattr(server, "load_vocab", lambda: [])
    monkeypatch.setattr(server.words, "add", lambda item, source: item)
    monkeypatch.setattr(server.words, "remove", lambda en: True)
    monkeypatch.setattr(server.words, "set_known", lambda en, known: None)
    monkeypatch.setattr(server.words, "remove_sentence", lambda sid: True)
    monkeypatch.setattr(server.words, "load_sentences", lambda: [dict(SENTENCE)])

    class Dic:
        def lookup(self, word):
            if word not in ("living", "organism", "city"):
                return None
            return {"en": "living", "phonetic": "ˈlɪvɪŋ", "zh": "adj. 活着的；有生命的",
                    "def": "alive", "pos": "adj"}

        def word(self, word):
            return {"tag": "cet6"} if word in ("living", "live") else {}

        def base_form(self, word):
            return "live" if word == "living" else word

    monkeypatch.setattr(server.i18n, "LIBRARY_DIR", tmp_path)
    monkeypatch.setattr(server.i18n, "SETTINGS_PATH", tmp_path / "language.json")
    server.i18n.save({"native": "zh-CN", "ui": "zh-CN"}, confirmed=True)
    monkeypatch.setattr(server.placement, "load_profile", lambda: {})
    monkeypatch.setattr(server.placement, "public_profile", lambda _: {"track": "cet6", "hasMdx": False})
    monkeypatch.setattr(server.goals, "load_profile", lambda: {})
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(mdx_dictionary, "FIXED_LDOCE_PATH", tmp_path / "missing.mdx")
    manager = mdx
    if manager is None:
        manager = mdx_dictionary.MdxDictionaryManager()
        manager.configure(mdx_dictionary.fixed_config())

    def analyze(directory, cue, dic, settings, track=None, force=False, explicit_engine=False):
        return {
            "source": "local", "cached": False,
            "structure": [{"segment": "The city", "role": "主语"}],
            "vocabulary": [{"word": "living", "lemma": "live", "pos": "adj", "meaning": "活着的",
                            "tags": ["六级"], "phonetic": "ˈlɪvɪŋ"}],
            "expressions": [{"phrase": "living organism", "explanation": "活的有机体"}],
        }

    monkeypatch.setattr("echoloop.sentence.analyze", analyze)
    app = SimpleNamespace(dic=Dic(), pipeline=None, mdx=manager)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread


@pytest.fixture
def dictionary_modern(tmp_path, monkeypatch):
    httpd, thread = _serve_dictionary(tmp_path, monkeypatch)
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


@pytest.fixture
def dictionary_mdx_modern(tmp_path, monkeypatch):
    """MDX backend with two dictionaries and one already-saved word."""
    mdx = FakeMdx()
    saved = [{"en": "living", "status": "learning", "srs": {"reps": 2}}]
    monkeypatch.setattr(server.placement, "public_profile", lambda _: {"track": "cet6", "hasMdx": True})
    httpd, thread = _serve_dictionary(tmp_path, monkeypatch, mdx=mdx, vocab=saved)
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", mdx
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()

DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await evaluate("window.__calls=[];const f=window.fetch;window.fetch=(u,o)=>{window.__calls.push({u:String(u),body:o&&o.body||''});return f(u,o)};true");
  await wait("!!document.querySelector('[data-testid=sentences-page]')");
  await wait("document.querySelector('[data-testid=sentences-page]').textContent.includes('living organism')");
  await check("!!document.querySelector('.sentence-en .w[data-w=city]')", 'sentence words are not marked');

  await evaluate("document.querySelector('.sentence-en .w[data-w=living]').click()");
  await wait("!!document.querySelector('[data-testid=word-card]')");
  await check("document.querySelector('[data-testid=word-card]').textContent.includes('living')", 'headword missing');
  await check("document.querySelector('[data-testid=word-card]').textContent.includes('ˈlɪvɪŋ')", 'phonetic missing');
  await check("document.querySelector('[data-testid=word-card]').textContent.includes('活着的')", 'meaning missing');
  await check("!document.querySelector('[data-testid=word-card]').textContent.includes('认识')", 'lookup word must not offer known');
  const popRect = await evaluate("(()=>{const r=document.querySelector('[data-testid=word-popover]').getBoundingClientRect();return [r.left,r.top,r.right,r.bottom,innerWidth,innerHeight]})()");
  if (!(popRect[0] >= 0 && popRect[1] >= 0 && popRect[2] <= popRect[4] && popRect[3] <= popRect[5])) throw Error('popover outside viewport');

  await evaluate("document.querySelector('[data-testid=word-card] [aria-pressed]').click()");
  await wait("window.__calls.some(c => c.u === '/api/vocab' && c.body)");
  const saved = await evaluate("window.__calls.find(c => c.u === '/api/vocab' && c.body).body");
  const payload = JSON.parse(saved);
  if (!(payload.key === 'w:living' && payload.sentence === 'The city is a living organism.' && payload.spans.length > 0)) throw Error('vocab payload incomplete');

  await evaluate("document.querySelector('.sentence-en .w[data-w=The]').click()");
  await wait("!!document.querySelector('[data-testid=word-card]') && document.querySelector('[data-testid=word-card]').textContent.includes('词典里没有找到')");
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await wait("!document.querySelector('[data-testid=word-popover]')");

  await check("!!Array.from(document.querySelectorAll('.sentence-actions button')).find(b => b.textContent.trim() === '跳转视频')", 'video jump action missing');
  await check("document.querySelector('[data-testid=sentences-page]').textContent.includes('1 句')", 'sentence count missing');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === '练习模式').click()");
  await wait("!!document.querySelector('.practice-box')");
  await evaluate("(()=>{const t=document.querySelector('.practice-box textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,'The city is a living organism.');t.dispatchEvent(new Event('input',{bubbles:true}));})()");
  await evaluate("Array.from(document.querySelectorAll('.practice-box button')).find(b => b.textContent.trim() === '核对').click()");
  await wait("!!document.querySelector('.dictation-score')");
  await check("document.querySelector('.dictation-score').classList.contains('good')", 'high score not marked good');
  await check("document.querySelector('.dictation-score').textContent.includes('得分 100%')", 'score text missing');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === '退出练习').click()");
  await wait("!document.querySelector('.practice-box')");

  await evaluate("Array.from(document.querySelectorAll('.sentence-actions button')).find(b => b.textContent.trim() === '解析').click()");
  await wait("!!document.querySelector('.lesson-content')");
  await evaluate("document.querySelector('.lesson-content .word-link').click()");
  await wait("!!document.querySelector('.lesson-dialog [data-testid=word-popover]')");
  const inline = await evaluate("(()=>{const p=document.querySelector('.lesson-dialog [data-testid=word-popover]');const r=p.getBoundingClientRect();const c=document.querySelector('.lesson-dialog').getBoundingClientRect();return [p.closest('.lesson-content')===null,r.left>=c.left-1,r.top>=c.top-1,r.right<=c.right+1,r.bottom<=c.bottom+1]})()");
  if (!(inline[0] && inline[1] && inline[2] && inline[3] && inline[4])) throw Error('inline popover clipped or mispositioned');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await wait("!!document.querySelector('.lesson-dialog') && !document.querySelector('.lesson-dialog [data-testid=word-popover]')");
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await wait("!document.querySelector('.lesson-dialog')");

  await check("document.documentElement.scrollWidth <= innerWidth + 1", 'narrow layout overflow');
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node.js with WebSocket are required")
def test_sentence_word_card_lookup_save_and_lesson(dictionary_modern, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", DRIVER, CHROME, str(port), str(tmp_path / "dictionary-cdp"),
         dictionary_modern + "/modern/#/sentences"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout


MDX_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await evaluate("window.__calls=[];const f=window.fetch;window.fetch=(u,o)=>{window.__calls.push({u:String(u),body:o&&o.body||''});return f(u,o)};true");
  await wait("!!document.querySelector('[data-testid=sentences-page]')");
  await wait("document.querySelector('[data-testid=sentences-page]').textContent.includes('living organism')");

  await evaluate("document.querySelector('.sentence-en .w[data-w=living]').click()");
  await wait("!!document.querySelector('[data-testid=word-card]')");
  await check("document.querySelector('[data-testid=word-card]').textContent.includes('已收藏')", 'saved state missing');
  await check("document.querySelector('[data-testid=word-card]').textContent.includes('在学词 · 已复习 2 次')", 'review count missing');
  await check("!window.__calls.some(c => c.u.includes('mdx=1'))", 'MDX must be lazy');

  await evaluate("document.querySelector('.mdx-toggle-btn').click()");
  await wait("!!document.querySelector('[data-testid=word-card] iframe')");
  await check("window.__calls.some(c => c.u.includes('w=living') && c.u.includes('mdx=1') && c.u.includes('fallback=living'))", 'MDX request missing fallback');
  await check("document.querySelectorAll('.mdx-tab').length === 2", 'dictionary tabs missing');
  const tabNames = await evaluate("Array.from(document.querySelectorAll('.mdx-tab')).map(t => t.textContent).join('|')");
  if (!(tabNames.includes('朗文') && tabNames.includes('牛津'))) throw Error('dictionary names missing: ' + tabNames);
  await check("document.querySelector('iframe.mdx-frame').getAttribute('sandbox') === ''", 'iframe sandbox missing');
  await check("document.querySelector('iframe.mdx-frame').getAttribute('srcdoc').includes(\"default-src 'none'\")", 'iframe CSP missing');
  await check("window.__pwned === undefined", 'sandboxed script executed');

  const before = await evaluate("window.__calls.filter(c => c.u.includes('mdx=1')).length");
  await evaluate("Array.from(document.querySelectorAll('.mdx-tools button')).find(b => b.textContent.trim() === '英英').click()");
  await wait("localStorage.getItem('mdxLangMode') === 'en'");
  const after = await evaluate("window.__calls.filter(c => c.u.includes('mdx=1')).length");
  if (after !== before) throw Error('language switch refetched MDX');
  await check("document.querySelector('iframe.mdx-frame').getAttribute('srcdoc').includes('data-mdx-mode=\"en\"')", 'language mode not applied');

  await evaluate("document.querySelector('.mdx-tab[aria-selected=false]').click()");
  await wait("document.querySelectorAll('.mdx-tab')[1].getAttribute('aria-selected') === 'true'");
  await check("!!document.querySelector('[data-testid=word-card] iframe')", 'tab switch lost frames');

  await evaluate("document.querySelector('[data-testid=word-card] [aria-pressed]').click()");
  await wait("window.__calls.some(c => c.u === '/api/vocab/living')");
  await check("window.__calls.some(c => c.u === '/api/vocab/living' && c.body === '')", 'delete request malformed');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await wait("!document.querySelector('[data-testid=word-popover]')");

  await evaluate("document.querySelector('.sentence-en .w[data-w=organism]').click()");
  await wait("!!document.querySelector('[data-testid=word-card]')");
  await evaluate("document.querySelector('.mdx-toggle-btn').click()");
  await wait("!!document.querySelector('.mdx-retry')");
  await evaluate("document.querySelector('.mdx-retry').click()");
  await wait("!!document.querySelector('[data-testid=word-card] iframe')");
  await check("window.__calls.filter(c => c.u.includes('w=organism') && c.u.includes('mdx=1')).length >= 2", 'retry did not refetch');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await wait("!document.querySelector('[data-testid=word-popover]')");

  await evaluate("Array.from(document.querySelectorAll('.sentence-actions button')).find(b => b.textContent.trim() === '解析').click()");
  await wait("!!document.querySelector('.lesson-content')");
  await evaluate("document.querySelector('.lesson-save').click()");
  await wait("window.__calls.some(c => c.u === '/api/vocab' && c.body && c.body.includes('p:living organism'))");
  await wait("document.querySelector('.lesson-save').getAttribute('aria-pressed') === 'true'");
  await check("document.querySelector('.lesson-save').getAttribute('aria-pressed') === 'true'", 'phrase star not toggled');
  await check("document.querySelector('.lesson-save').classList.contains('is-saved')", 'phrase star style missing');
  await evaluate("document.querySelector('.lesson-save').click()");
  await wait("document.querySelector('.lesson-save').getAttribute('aria-pressed') === 'false'");
  await check("window.__calls.some(c => c.u === '/api/vocab/living%20organism')", 'phrase delete request missing');
  await check("!document.querySelector('.lesson-save').classList.contains('is-saved')", 'phrase star not cleared');

  await check("document.documentElement.scrollWidth <= innerWidth + 1", 'narrow layout overflow');
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node.js with WebSocket are required")
def test_mdx_lazy_dictionaries_language_retry_and_phrase_star(dictionary_mdx_modern, tmp_path):
    url, mdx = dictionary_mdx_modern
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", MDX_DRIVER, CHROME, str(port), str(tmp_path / "dictionary-mdx-cdp"),
         url + "/modern/#/sentences"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout
    assert any(word == "organism" for word, _ in mdx.calls), "retry never reached the MDX backend"
