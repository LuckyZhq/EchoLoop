import re
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_knowledge_frontend import CHROME, STATIC


def _node_with_websocket():
    node = shutil.which("node")
    if not node:
        return None
    try:
        result = subprocess.run([node, "-e", "process.exit(typeof WebSocket === 'function' ? 0 : 1)"],
                                capture_output=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return node if result.returncode == 0 else None


NODE = _node_with_websocket()


PAGE = r'''<!doctype html><html><head><link rel="stylesheet" href="/static/css/player.css"></head><body>
<mark id="anchor" data-key="w:test" style="position:fixed;right:12px;bottom:12px">testing</mark>
<span id="plainWord" class="w" data-w="offering" data-k="0" style="position:fixed;left:16px;top:16px">offering</span>
<span id="ldoceWord" class="w" data-w="remember" data-k="2" style="position:fixed;left:16px;top:48px">remember</span>
<span id="noMdxWord" class="w" data-w="bare" data-k="1" style="position:fixed;left:96px;top:16px">bare</span>
<div id="pop" class="pop"></div><output id="result">WAITING</output>
<script src="/static/common.js"></script><script>
(async () => {
 const out = document.querySelector('#result'), pop = document.querySelector('#pop');
 const check = (v, msg) => { if (!v) throw Error(msg); };
 const tick = () => new Promise(r => setTimeout(r, 50));
 const calls = [];
 const pending = [];
 api = url => { calls.push(url); return new Promise(resolve => pending.push(resolve)); };
 setMdxAvailable(true);
 const anchor = document.querySelector('#anchor');
 const plainWord = document.querySelector('#plainWord');
 const ldoceWord = document.querySelector('#ldoceWord');
 const noMdxWord = document.querySelector('#noMdxWord');
 const cue = {i:0, notes:{'w:test':{type:'word',en:'test',zh:'example',tags:['六级']}}};
 try {
   await showWordCard(anchor, cue);
   check(calls.length === 0, 'mark click must not trigger auto lookup');
   check(pop.classList.contains('show') && !pop.classList.contains('pop-expanded'), 'expected compact popover initially');
   const toggle = pop.querySelector('[data-mdx-toggle]');
   check(toggle && toggle.getAttribute('aria-expanded') === 'false', 'missing collapsed toggle button');
   check(pop.querySelector('.tagrow') && pop.querySelector('[data-mdx-section]'), 'tagrow or mdx section missing');
   check((pop.querySelector('.tagrow').compareDocumentPosition(pop.querySelector('[data-mdx-section]')) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0, 'tagrow must stay above mdx section');
   toggle.click();
   check(calls.length === 1 && calls[0].includes('mdx=1') && calls[0].includes('fallback=test'), 'toggle did not request mdx=1 with fallback');
   check(pop.classList.contains('pop-expanded'), 'pop should expand on toggle click');
   pending.shift()({hasMdx:true, mdx:[
     {dictionaryId:'d1',dictionaryName:'Example dictionary',keyText:'testing',html:'<p>definition</p><img src="/external-probe"><script>parent.mdxExecuted=true<\/script>'},
     {dictionaryId:'d2',dictionaryName:'Second dictionary',keyText:'test',html:'<p>second sense</p>'}
   ]});
   await tick();
   const frames = pop.querySelectorAll('iframe'), slot = pop.querySelector('[data-mdx-entries]');
   check(slot && frames.length === 2, 'mounted iframes missing');
   check(frames[0].title === 'Example dictionary', 'iframe title');
   check(frames[0].hasAttribute('sandbox') && frames[0].getAttribute('sandbox') === '', 'iframe sandbox');
   check(frames[0].srcdoc.includes("default-src 'none'") && frames[0].srcdoc.includes('img-src data:'), 'CSP');
   check(!window.mdxExecuted, 'iframe script executed');
   check(!pop.querySelector('[data-mdx-lang]'), 'monolingual entries must not show bilingual toggle');
   check(pop.querySelector('.mdx-headword-badge')?.textContent === '词条：testing', 'missing keyText discrepancy badge');
   const tabs = pop.querySelectorAll('[data-mdx-tab]');
   check(tabs.length === 2 && tabs[0].classList.contains('is-active'), 'expected multi-dictionary tabs');
   const fh0 = frames[0].getBoundingClientRect().height;
   check(fh0 >= 80 && fh0 <= 480, 'frame[0] height out of bounds: ' + fh0);
   tabs[1].click();
   check(tabs[1].classList.contains('is-active') && pop.querySelector('[data-mdx-pane="0"]').hidden && !pop.querySelector('[data-mdx-pane="1"]').hidden, 'tab switch failed');
   const rect = pop.getBoundingClientRect();
   check(rect.left >= 0 && rect.right <= innerWidth && rect.top >= 0 && rect.bottom <= innerHeight, 'popup outside viewport after expand');
   check(pop.scrollWidth <= pop.clientWidth + 1, 'horizontal overflow in pop');
   const fh1 = frames[1].getBoundingClientRect().height;
   check(fh1 >= 80 && fh1 <= 480, 'frame[1] height out of bounds: ' + fh1);
   toggle.click();
   check(!pop.classList.contains('pop-expanded') && pop.querySelector('[data-mdx-panel]').hidden, 'collapse failed');
   toggle.click();
   await tick();
   check(calls.length === 1, 'second expand should hit cache');

   const plainCard = showWordCard(plainWord, {i:0, text:'offering'});
   check(calls[1] === '/api/lookup?w=offering&mdx=0', 'plain word must request mdx=0');
   pending.shift()({en:'offer', zh:'v. 提供', tags:['六级'], hasMdx:true, mdx:[]});
   await plainCard;
   check(!pop.classList.contains('pop-expanded') && pop.querySelector('[data-mdx-toggle]'), 'plain word compact state');
   pop.querySelector('[data-mdx-toggle]').click();
   check(calls[2] === '/api/lookup?w=offering&mdx=1&fallback=offer', 'plain word expand must use surface and fallback=n.en');
   pending.shift()({hasMdx:true, mdx:[]});
   await tick();
   check(pop.querySelector('.mdx-empty')?.textContent.includes('未收录'), 'missing empty state text');

   const ldoceCard = showWordCard(ldoceWord, {i:0, text:'remember'});
   pending.shift()({en:'remember', phonetic:"ri'membә", zh:'vt. 记得', tags:[], hasMdx:true, mdx:[]});
   await ldoceCard;
   pop.querySelector('[data-mdx-toggle]').click();
   pending.shift()({hasMdx:true, mdx:[{
     dictionaryId:'ld',
     dictionaryName:'朗文当代英语词典英汉双解词典',
     keyText:'remember',
     html:'<div class="ldoce-head ldoce-head-primary" data-mdx-headword="remember" data-mdx-phonetic="rɪˈmɛmbɚ ; rɪˈmembə"><span class="ldoce-head-word">re∙mem∙ber</span><span class="ldoce-head-phon">rɪˈmembə</span></div><div class="ldoce-pos-row"><span class="ldoce-pos">verb</span></div><section class="ldoce-sense"><div class="ldoce-sense-head"><span class="ldoce-sense-num">1.</span></div><div class="ldoce-def">To recall</div><div class="ldoce-cn-def" data-mdx-cn="1">记得</div></section>'
   }]});
   await tick();
   const dictNameEl = pop.querySelector('.mdx-dict-name');
   check(dictNameEl?.textContent === '朗文 LDOCE' && dictNameEl.title === '朗文当代英语词典英汉双解词典', 'short dict name or title mismatch');
   const panelStyle = getComputedStyle(pop.querySelector('.mdx-panel'));
   check(panelStyle.borderTopWidth === '0px' && panelStyle.paddingTop === '0px', 'mdx-panel should have no nested card border/padding');
   const ldoceFrame = pop.querySelector('iframe');
   check(ldoceFrame.srcdoc.includes('data-hide-head="1"') && ldoceFrame.srcdoc.includes('data-hide-phonetic="1"'), 'duplicate headword and phonetic not hidden');
   check(ldoceFrame.srcdoc.includes('data-mdx-mode="bilingual"'), 'expected bilingual mode default');
   check(ldoceFrame.contentDocument === null, 'sandbox="" must keep contentDocument null');
   const closedEst = estimateMdxFrameHeight(
     '<section class="ldoce-sense"><div class="ldoce-def">Core</div><details class="ldoce-fold ldoce-examples"><summary class="ldoce-fold-summary">Examples (3)</summary><div class="ldoce-example-list"><div class="ldoce-example-item"><div class="ldoce-example-en">One long example sentence here for testing folded height.</div></div><div class="ldoce-example-item"><div class="ldoce-example-en">Two long example sentence here for testing folded height.</div></div><div class="ldoce-example-item"><div class="ldoce-example-en">Three long example sentence here for testing folded height.</div></div></div></details></section>'
   );
   const openEst = estimateMdxFrameHeight(
     '<section class="ldoce-sense"><div class="ldoce-def">Core</div><details open class="ldoce-fold ldoce-examples"><summary class="ldoce-fold-summary">Examples (3)</summary><div class="ldoce-example-list"><div class="ldoce-example-item"><div class="ldoce-example-en">One long example sentence here for testing folded height.</div></div><div class="ldoce-example-item"><div class="ldoce-example-en">Two long example sentence here for testing folded height.</div></div><div class="ldoce-example-item"><div class="ldoce-example-en">Three long example sentence here for testing folded height.</div></div></div></details></section>'
   );
   check(closedEst < openEst, 'closed details must contribute less estimated height than open details');
   const callsBeforeToggle = calls.length;
   const enBtn = pop.querySelector('[data-mdx-lang="en"]');
   check(enBtn, 'missing bilingual toggle');
   enBtn.click();
   await tick();
   check(calls.length === callsBeforeToggle, 'bilingual toggle must not trigger extra lookup');
   check(pop.querySelector('iframe').srcdoc.includes('data-mdx-mode="en"'), 'failed to switch to English-only mode');
   setMdxLangMode('bilingual');

   const noMdxCard = showWordCard(noMdxWord, {i:0, text:'bare'});
   pending.shift()({en:'bare', zh:'adj. 光秃的', hasMdx:false, mdx:[]});
   await noMdxCard;
   check(!pop.querySelector('[data-mdx-toggle]'), 'toggle button should hide when hasMdx is false');

   setMdxAvailable(true);
   await showWordCard(anchor, {i:0, notes:{'w:test':{type:'word',en:'late',zh:'late'}}});
   pop.querySelector('[data-mdx-toggle]').click();
   check(pending.length === 1, 'second toggle should queue request');
   hidePop();
   pending.shift()({hasMdx:true, mdx:[{dictionaryId:'d3',dictionaryName:'Late',keyText:'late',html:'late'}]});
   await tick();
   check(!pop.classList.contains('show') && !pop.querySelector('iframe'), 'late response mounted after close');
   out.textContent = 'PASS';
 } catch(e) { out.textContent = 'FAIL: ' + e.message; }
})();
</script></body></html>'''


@pytest.mark.skipif(not CHROME, reason='Chrome or Edge is not installed')
def test_mdx_mark_async_frame_and_close(tmp_path):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path.startswith('/static/'):
                path = STATIC / self.path.removeprefix('/static/')
                if not path.is_file():
                    self.send_error(404)
                    return
                body = path.read_bytes()
                kind = 'text/css' if path.suffix == '.css' else 'application/javascript'
            else:
                body, kind = PAGE.encode(), 'text/html; charset=utf-8'
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([CHROME, '--headless=new', '--disable-gpu',
            '--disable-dev-shm-usage', f'--user-data-dir={tmp_path / "profile"}',
            '--window-size=800,600', '--virtual-time-budget=5000', '--dump-dom',
            f'http://127.0.0.1:{server.server_port}/'], capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=30, check=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    match = re.search(r'<output id="result">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == 'PASS', match.group(1) if match else result.stderr
    assert '/external-probe' not in requests


SETTINGS_SETUP = r'''<script>
window.mdxCalls = [];
window.fetch = async (url, options = {}) => {
  if (String(url) === '/api/settings/dictionaries') {
    mdxCalls.push(options.method || 'GET');
    const state = new URLSearchParams(location.search).get('state') || 'ready';
    return Response.json({dictionaries:[{id:'ldoce',name:'朗文当代英语词典英汉双解词典',path:'data/dictionary/朗文当代英语词典英汉双解词典.mdx',status:state,exists:state !== 'missing',enabled:true,error:state === 'error' ? 'Invalid MDX' : null}]});
  }
  return Response.json({});
};
</script>'''

# Use the DevTools protocol to send a real keyboard event; synthetic KeyboardEvents do not
# perform the browser's default form submission.
SETTINGS_DRIVER = r'''
const {spawn} = require('node:child_process');
const [chrome, port, profile, url] = process.argv.slice(1);
const browser = spawn(chrome, ['--headless=new','--disable-gpu',`--remote-debugging-port=${port}`,
  `--user-data-dir=${profile}`,'about:blank'], {stdio:'ignore'});
const pause = ms => new Promise(r => setTimeout(r,ms));
(async () => {
  let tabs;
  for (let i=0;i<100;i++) { try { tabs=await (await fetch(`http://127.0.0.1:${port}/json`)).json(); break; } catch { await pause(100); } }
  if (!tabs) throw Error('Chrome debugging endpoint unavailable');
  const ws = new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise((resolve,reject) => { ws.onopen=resolve; ws.onerror=reject; });
  let id=0; const pending=new Map();
  ws.onmessage = e => { const msg=JSON.parse(e.data); if (msg.id && pending.has(msg.id)) { const [resolve,reject]=pending.get(msg.id); pending.delete(msg.id); msg.error ? reject(Error(msg.error.message)) : resolve(msg.result); } };
  const call = (method,params={}) => new Promise((resolve,reject) => { const n=++id; pending.set(n,[resolve,reject]); ws.send(JSON.stringify({id:n,method,params})); });
  const evaluate = async expression => { const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true}); if(r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
  const wait = async expression => { for(let i=0;i<100;i++){ if(!!(await evaluate(expression))) return; await pause(50); } throw Error('timed out: '+expression); };
  await call('Emulation.setDeviceMetricsOverride',{width:360,height:800,deviceScaleFactor:1,mobile:true});
  await call('Page.navigate',{url});
  const check = async (expression,msg) => { if (!await evaluate(expression)) throw Error(msg); };
  for (const state of ['ready','unloaded','missing','error']) {
    await call('Page.navigate',{url:url+'?state='+state});
    await wait("document.querySelector('[data-mdx-state]')?.dataset.mdxState === '"+state+"'");
    await check("!document.querySelector('#mdxDictionaries input, #mdxDictionaries button, #mdxDictionaries form')",'dictionary settings must be read-only');
    await check("document.querySelector('#mdxDictList').textContent.includes('朗文当代英语词典英汉双解词典.mdx')",'fixed path missing');
    await check("mdxCalls.length === 1 && mdxCalls.every(m => m === 'GET')",'status should only use GET');
    await check("document.querySelector('#mdxDictionaries').scrollWidth <= document.querySelector('#mdxDictionaries').clientWidth + 1",'narrow layout overflow');
    if (state === 'error') await check("document.querySelector('#mdxDictList').textContent.includes('Invalid MDX')",'missing error detail');
  }
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
'''


@pytest.mark.skipif(not CHROME or not NODE, reason='Chrome/Edge and Node.js with WebSocket are required')
def test_mdx_settings_readonly_status_and_narrow_layout(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith('/static/'):
                path = STATIC / self.path.removeprefix('/static/')
                if not path.is_file():
                    self.send_error(404)
                    return
                body = path.read_bytes()
                kind = 'text/css' if path.suffix == '.css' else 'application/javascript'
            else:
                page = (STATIC / 'settings.html').read_text(encoding='utf-8')
                body = page.replace('<script src="/static/common.js"></script>', SETTINGS_SETUP + '<script src="/static/common.js"></script>').encode()
                kind = 'text/html; charset=utf-8'
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        debug_port = sock.getsockname()[1]
    try:
        result = subprocess.run([NODE, '-e', SETTINGS_DRIVER, CHROME, str(debug_port),
            str(tmp_path / 'profile'), f'http://127.0.0.1:{server.server_port}/settings/data'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    assert result.returncode == 0, result.stderr
    assert 'PASS' in result.stdout


FOLD_PAGE = r'''<!doctype html><html><head><link rel="stylesheet" href="/static/app.css"></head>
<body class="article-page">
<span id="w" class="w" data-w="fast" style="position:fixed;left:40px;top:40px">fast</span>
<div id="pop" class="pop"></div>
<script src="/static/common.js"></script><script>
window.lookupCount = 0;
window.setThemeMode = (theme, eyecare) => {
  document.documentElement.dataset.theme = theme;
  if (eyecare) document.body.dataset.eyecare = "1";
  else delete document.body.dataset.eyecare;
};
api = async url => {
  window.lookupCount++;
  if (url.includes('mdx=0')) {
    return {en:'fast', phonetic:'fɑːst', zh:'adj. 快的', tags:[], hasMdx:true, mdx:[]};
  }
  return {
    hasMdx: true,
    mdx: [{
      dictionaryId: 'ld',
      dictionaryName: '朗文当代英语词典英汉双解词典',
      keyText: 'fast',
      html: window.__LDOCE_HTML__
    }]
  };
};
</script></body></html>'''

FOLD_DRIVER = r'''
const {spawn} = require('node:child_process');
const [chrome, port, profile, url] = process.argv.slice(1);
const browser = spawn(chrome, ['--headless=new','--disable-gpu',`--remote-debugging-port=${port}`,
  `--user-data-dir=${profile}`,'about:blank'], {stdio:'ignore'});
const pause = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  let tabs;
  for (let i=0;i<100;i++) { try { tabs=await (await fetch(`http://127.0.0.1:${port}/json`)).json(); break; } catch { await pause(100); } }
  if (!tabs) throw Error('Chrome debugging endpoint unavailable');
  const ws = new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise((resolve,reject) => { ws.onopen=resolve; ws.onerror=reject; });
  let id=0; const pending=new Map();
  ws.onmessage = e => {
    const msg=JSON.parse(e.data);
    if (msg.id && pending.has(msg.id)) {
      const [resolve,reject]=pending.get(msg.id); pending.delete(msg.id);
      msg.error ? reject(Error(msg.error.message)) : resolve(msg.result);
    }
  };
  const call = (method,params={},sessionId=undefined) => new Promise((resolve,reject) => {
    const n=++id; pending.set(n,[resolve,reject]);
    const payload = {id:n,method,params};
    if (sessionId) payload.sessionId = sessionId;
    ws.send(JSON.stringify(payload));
  });
  const evaluate = async expression => {
    const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    if(r.exceptionDetails) throw Error(r.exceptionDetails.text);
    return r.result.value;
  };
  const wait = async expression => { for(let i=0;i<100;i++){ if(await evaluate(expression)) return; await pause(40); } throw Error('timed out: '+expression); };
  const check = (v, msg) => { if (!v) throw Error(msg); };

  await call('DOM.enable');
  await call('Page.enable');
  await call('Target.setDiscoverTargets', {discover: true});
  await call('Emulation.setDeviceMetricsOverride',{width:1000,height:800,deviceScaleFactor:1,mobile:false});
  await call('Page.navigate',{url});
  await wait("typeof showWordCard === 'function'");

  await evaluate("showWordCard(document.querySelector('#w'), {i:0, text:'fast'})");
  await wait("document.querySelector('#pop.show [data-mdx-toggle]') !== null");
  await evaluate("document.querySelector('[data-mdx-toggle]').click()");
  await wait("document.querySelector('#pop iframe') !== null");
  await pause(80);

  const getIframeContext = async () => {
    const tree = await call('Page.getFrameTree');
    const childFrameId = tree.frameTree?.childFrames?.[0]?.frame?.id || null;
    if (childFrameId) {
      const world = await call('Page.createIsolatedWorld', {frameId: childFrameId, worldName: 'cdp_test'});
      return {
        evalInFrame: async fnStr => {
          const r = await call('Runtime.evaluate', {
            expression: `(${fnStr}).call(document)`,
            contextId: world.executionContextId,
            returnByValue: true,
          });
          if (r.exceptionDetails) throw Error(r.exceptionDetails.text);
          return r.result.value;
        },
      };
    }
    let iframeTarget = null;
    for (let i = 0; i < 40; i++) {
      const {targetInfos} = await call('Target.getTargets');
      iframeTarget = (targetInfos || []).find(t => t.type === 'iframe');
      if (iframeTarget) break;
      await pause(25);
    }
    if (!iframeTarget) throw Error('sandboxed iframe target not found via CDP');
    const {sessionId} = await call('Target.attachToTarget', {targetId: iframeTarget.targetId, flatten: true});
    return {
      evalInFrame: async fnStr => {
        const r = await call('Runtime.evaluate', {
          expression: `(${fnStr}).call(document)`,
          returnByValue: true,
        }, sessionId);
        if (r.exceptionDetails) throw Error(r.exceptionDetails.text);
        return r.result.value;
      },
    };
  };

  let {evalInFrame} = await getIframeContext();
  const initial = await evalInFrame(`function() {
    const ds = [...this.querySelectorAll('details.ldoce-fold')];
    const defs = [...this.querySelectorAll('.ldoce-def')];
    const cnDefs = [...this.querySelectorAll('.ldoce-cn-def')];
    const notes = [...this.querySelectorAll('.ldoce-note')];
    const patItems = [...this.querySelectorAll('.ldoce-pattern-item')];
    const xrefs = [...this.querySelectorAll('.ldoce-xref')];
    const exItems = [...this.querySelectorAll('.ldoce-example-item')];
    const sense0 = this.querySelector('.ldoce-sense');
    const numRect = sense0.querySelector('.ldoce-sense-num-col').getBoundingClientRect();
    const bodyRect = sense0.querySelector('.ldoce-sense-body').getBoundingClientRect();
    const auxRects = [...sense0.querySelectorAll('.ldoce-sense-aux > details > summary')].map(s => s.getBoundingClientRect());
    const box = ds[0].querySelector('summary').getBoundingClientRect();
    const docEl = this.documentElement;
    return {
      foldCount: ds.length,
      allClosed: ds.every(d => !d.open),
      visibleSummaries: ds.map(d => {
        const s = d.querySelector('summary');
        return [...s.querySelectorAll('span')].filter(sp => getComputedStyle(sp).display !== 'none' && !sp.closest('[data-mdx-en]')).map(sp => sp.textContent).join('').trim() || s.innerText.replace(/\\s+/g,' ').trim();
      }),
      innerTexts: ds.map(d => d.querySelector('summary').innerText.replace(/\\s+/g,' ').trim()),
      twoColumnOk: numRect.right <= bodyRect.left + 1 && Math.abs(numRect.top - bodyRect.top) < 20,
      auxHorizontalOk: auxRects.length === 3 && Math.abs(auxRects[0].top - auxRects[1].top) < 4 && Math.abs(auxRects[1].top - auxRects[2].top) < 4 && auxRects[0].left < auxRects[1].left && auxRects[1].left < auxRects[2].left,
      defsVisible: defs.every(el => el.offsetHeight > 0),
      cnDefsVisible: cnDefs.every(el => el.offsetHeight > 0),
      notesVisible: notes.every(el => el.offsetHeight > 0),
      patsHidden: patItems.every(el => el.offsetHeight === 0),
      xrefsHidden: xrefs.every(el => el.offsetHeight === 0),
      examplesHidden: exItems.every(el => el.offsetHeight === 0),
      overflowX: docEl.scrollWidth > docEl.clientWidth + 1,
      sumRect: {left: box.left, top: box.top, width: box.width, height: box.height},
      bg: getComputedStyle(this.body).backgroundColor,
      fg: getComputedStyle(this.body).color,
    };
  }`);

  check(initial.foldCount === 4, 'expected 4 independent fold groups (ex/pat/xref + ex), got ' + initial.foldCount);
  check(initial.allClosed, 'all details must start closed');
  check(initial.twoColumnOk, 'expected 2-column sense grid layout');
  check(initial.auxHorizontalOk, 'sense-1 fold triggers should align horizontally on one row: ' + JSON.stringify(initial));
  check(initial.innerTexts[0] === '例句(2)' && initial.innerTexts[1] === '搭配(1)' && initial.innerTexts[2] === '参见(1)' && initial.innerTexts[3] === '例句(1)', 'unexpected bilingual summaries: ' + JSON.stringify(initial.innerTexts));
  check(initial.defsVisible && initial.cnDefsVisible && initial.notesVisible, 'core content must be visible initially');
  check(initial.examplesHidden && initial.patsHidden && initial.xrefsHidden, 'examples, patterns, and xrefs inside closed details must be hidden');
  check(!initial.overflowX, 'horizontal overflow inside iframe');

  const frameRect = await evaluate("(() => { const r = document.querySelector('#pop iframe').getBoundingClientRect(); return {left:r.left, top:r.top}; })()");
  const clickX = Math.round(frameRect.left + initial.sumRect.left + 20);
  const clickY = Math.round(frameRect.top + initial.sumRect.top + initial.sumRect.height / 2);
  await call('Input.dispatchMouseEvent', {type:'mousePressed', x:clickX, y:clickY, button:'left', clickCount:1});
  await call('Input.dispatchMouseEvent', {type:'mouseReleased', x:clickX, y:clickY, button:'left', clickCount:1});
  await pause(40);

  const afterOpen = await evalInFrame(`function() {
    const ds = [...this.querySelectorAll('details.ldoce-fold')];
    const ex0 = ds[0].querySelector('.ldoce-example-item');
    const cn0 = ds[0].querySelector('.ldoce-example-cn');
    return {
      openStates: ds.map(d => d.open),
      ex0Visible: ex0.offsetHeight > 0,
      cn0Visible: cn0.offsetHeight > 0,
    };
  }`);
  check(afterOpen.openStates[0] === true && afterOpen.openStates.slice(1).every(v => !v), 'only clicked fold should open: ' + JSON.stringify(afterOpen.openStates));
  check(afterOpen.ex0Visible && afterOpen.cn0Visible, 'example and its Chinese translation must become visible when opened');

  await call('Input.dispatchMouseEvent', {type:'mousePressed', x:clickX, y:clickY, button:'left', clickCount:1});
  await call('Input.dispatchMouseEvent', {type:'mouseReleased', x:clickX, y:clickY, button:'left', clickCount:1});
  await pause(40);
  const afterClose = await evalInFrame(`function() { return [...this.querySelectorAll('details.ldoce-fold')].map(d => d.open); }`);
  check(afterClose.every(v => !v), 'clicked fold should close');

  const lookupsBefore = await evaluate("window.lookupCount");
  await evaluate("document.querySelector('[data-mdx-lang=\"en\"]').click()");
  await pause(60);
  check(await evaluate("window.lookupCount") === lookupsBefore, 'switching mode triggered extra lookup');
  ({evalInFrame} = await getIframeContext());
  const enMode = await evalInFrame(`function() {
    const ds = [...this.querySelectorAll('details.ldoce-fold')];
    const cnEls = [...this.querySelectorAll('[data-mdx-cn=\"1\"]')];
    return {
      allClosed: ds.every(d => !d.open),
      cnHidden: cnEls.every(el => getComputedStyle(el).display === 'none'),
      innerTexts: ds.map(d => d.querySelector('summary').innerText.replace(/\\s+/g,' ').trim()),
      defVisible: this.querySelector('.ldoce-def').offsetHeight > 0,
    };
  }`);
  check(enMode.allClosed && enMode.cnHidden && enMode.defVisible, 'English-only mode failed: ' + JSON.stringify(enMode));
  check(enMode.innerTexts[0] === 'Examples(2)' && enMode.innerTexts[1] === 'Patterns(1)' && enMode.innerTexts[2] === 'See also(1)', 'unexpected English summaries: ' + JSON.stringify(enMode.innerTexts));

  await evaluate("setMdxLangMode('bilingual'); setThemeMode('light', false); document.querySelector('[data-mdx-lang=\"bilingual\"]').click();");
  await pause(60);
  ({evalInFrame} = await getIframeContext());
  const lightTheme = await evalInFrame(`function() { return {bg: getComputedStyle(this.body).backgroundColor, fg: getComputedStyle(this.body).color}; }`);

  await evaluate("setThemeMode('dark', true); showWordCard(document.querySelector('#w'), {i:0, text:'fast'});");
  await wait("document.querySelector('#pop.show [data-mdx-toggle]') !== null");
  await evaluate("document.querySelector('[data-mdx-toggle]').click()");
  await wait("document.querySelector('#pop iframe') !== null");
  await pause(60);
  ({evalInFrame} = await getIframeContext());
  const darkEyeTheme = await evalInFrame(`function() { return {bg: getComputedStyle(this.body).backgroundColor, fg: getComputedStyle(this.body).color}; }`);
  check(lightTheme.bg !== darkEyeTheme.bg && lightTheme.fg !== darkEyeTheme.fg, 'theme variables did not adapt between light and dark-eyecare');

  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
'''


@pytest.mark.skipif(not CHROME or not NODE, reason='Chrome/Edge and Node.js with WebSocket are required')
def test_mdx_ldoce_progressive_disclosure_in_chrome(tmp_path):
    import json
    from echoloop import mdx_dictionary as mdxmod

    raw_ldoce = (
        '<b style="color:blue;font-size:150%">fast</b><hr color=blue noshade>'
        '<font color=blue>fast¹</font> / <font face="Kingsoft Phonetic Plain">fAst</font> /'
        '<BR><font color=red>◙</font><b style="color:darkred">adj</b>'
        '<BR><b>1. </b><font><i style="color:darkgreen">[I]</i> moving quickly</font>'
        '<BR><font color=#ff5000>• 快的;</font>'
        '<BR>--›<b> <a href="entry://slow">slow</a> </b>'
        '<BR><b style="color:#0044ff">&nbsp;»fast enough</b>'
        '<BR><font color=#0044ff>&nbsp;»a fast car</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;一辆快车</font>'
        '<BR><font color=#0044ff>&nbsp;»How fast were you going?</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;你当时开得多快？</font>'
        '<BR><b>2. </b><b style="color:blue">hold fast</b>, <font>to hold tightly</font>'
        '<BR><font color=#ff5000>• 紧紧抓住;</font>'
        '<BR><font color=#0044ff>&nbsp;»Hold fast to the rope.</font>'
        '<BR><font style="color:#039;font-size:90%">&nbsp;&nbsp;紧紧抓住绳子。</font>'
        '<BR><b style="color:red">※ </b>Use <b>quickly</b> for actions.'
    )
    sanitized_html = mdxmod.sanitize_mdx_html(raw_ldoce)
    page_html = FOLD_PAGE.replace(
        "<script src=\"/static/common.js\"></script>",
        f"<script>window.__LDOCE_HTML__ = {json.dumps(sanitized_html)};</script><script src=\"/static/common.js\"></script>",
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith('/static/'):
                path = STATIC / self.path.removeprefix('/static/')
                if not path.is_file():
                    self.send_error(404)
                    return
                body = path.read_bytes()
                kind = 'text/css' if path.suffix == '.css' else 'application/javascript'
            else:
                body = page_html.encode('utf-8')
                kind = 'text/html; charset=utf-8'
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        debug_port = sock.getsockname()[1]
    try:
        result = subprocess.run(
            [NODE, '-e', FOLD_DRIVER, CHROME, str(debug_port), str(tmp_path / 'profile'), f'http://127.0.0.1:{server.server_port}/'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30,
        )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    assert result.returncode == 0, result.stderr
    assert 'PASS' in result.stdout
