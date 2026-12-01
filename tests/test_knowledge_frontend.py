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


STATIC = Path(__file__).resolve().parents[1] / "src/echoloop/static"
CHROME = next((path for path in (
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
    str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
) if path and Path(path).is_file()), None)


PREPARE = r'''<script>
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const baseRule = {category:'linking', practice:'produce', register:'all', accent_note:'all',
  preview_text:'', preview_ipa:'', summary_zh:'summary', strategy_zh:'', triggers:[], exceptions:[],
  articulation_zh:'', listening_zh:'', demo_accent:'en-US', demo_style:'casual',
  examples:[{text:'First example',zh:'',note:''},{text:'Second example',zh:'',note:''}]};
const rules = [
  {...baseRule,id:'cv_linking',title_zh:'CV',title_en:'CV'},
  {...baseRule,id:'glide_j',title_zh:'Glide',title_en:'Glide'},
  {...baseRule,id:'linking_r',title_zh:'Linking R',title_en:'Linking R'},
  {...baseRule,id:'other',category:'other',title_zh:'Other',title_en:'Other'}
];
const payload = {categories:[{id:'linking',title_zh:'Linking'},{id:'other',title_zh:'Other'}], rules,
  aliases:{linking:'cv_linking'}, cheatsheets:{weak_forms:[],contractions:[],ipa_symbols:[]}, sandbox_presets:['Old sample']};
localStorage.setItem('csAccent','en-GB');
localStorage.setItem('csStyle','casual');
localStorage.setItem('csDisplay','ipa');
const requests = [], neuralRequests = [], spoken = [];
window.addEventListener('error', e => { const out = document.querySelector('#knowledge-test'); if (out) out.textContent = 'ERROR: ' + e.message; });
window.addEventListener('unhandledrejection', e => { const out = document.querySelector('#knowledge-test'); if (out) out.textContent = 'REJECTION: ' + e.reason; });
const api = async () => payload;
const useNeural = () => true;
const neuralState = () => new Promise(resolve => neuralRequests.push(resolve));
const speechUrl = text => '/tts?text=' + encodeURIComponent(text);
const readPreference = () => 'us';
const VOICE_ACCENTS = {uk:{lang:'en-GB'}};
const pickVoice = () => null;
const toast = () => {};
const ttsAudio = {playCount:0, pauseCount:0, pause(){this.pauseCount++}, play(){this.playCount++; return Promise.resolve()}};
Object.defineProperty(window, 'speechSynthesis', {value:{cancel(){}, speak(utterance){spoken.push(utterance)}}, configurable:true});
window.SpeechSynthesisUtterance = class { constructor(text){this.text=text} };
window.fetch = (url, options = {}) => {
  if (String(url).includes('annotate-batch')) {
    return new Promise(resolve => requests.push({body:JSON.parse(options.body), resolve}));
  }
  return Promise.resolve(new Response('{}', {headers:{'content-type':'application/json'}}));
};
</script>'''


CHECK = r'''<output id="knowledge-test">WAITING</output><script type="module">
const out = document.querySelector('#knowledge-test');
out.textContent = 'START';
const check = (condition, message) => { if (!condition) throw new Error(message); };
const wait = async predicate => {
  for (let i=0; i<150; i++) { if (predicate()) return; await new Promise(r => setTimeout(r, 10)); }
  throw new Error('timed out waiting for page state');
};
const tick = () => new Promise(r => setTimeout(r, 0));
const request = async (text, style) => {
  await wait(() => requests.some(r => r.body.sentences.includes(text) && (!style || r.body.style === style)));
  return requests.find(r => r.body.sentences.includes(text) && (!style || r.body.style === style));
};
const data = (text, style, genericOnly = false) => {
  if (text === 'Mix rules Test here') {
    return {text,tokens:[
      {idx:3,text:'Mix',char_start:0,char_end:3,phenomena:['linking'],surface_phones:[{id:'p3-0',display:'a'}]},
      {idx:9,text:'rules',char_start:4,char_end:9,phenomena:['linking'],surface_phones:[{id:'p9-0',display:'b'}]},
      {idx:12,text:'Test',char_start:10,char_end:14,phenomena:['linking'],surface_phones:[{id:'p12-0',display:'c'}]},
      {idx:18,text:'here',char_start:15,char_end:19,phenomena:['linking'],surface_phones:[{id:'p18-0',display:'d'}]}
    ],links:[{type:'linking',from_phone_id:'p3-0',to_phone_id:'p9-0'},
      {type:'linking_r',from_phone_id:'p3-0',to_phone_id:'p9-0'},
      {type:'cv_linking',from_phone_id:'p12-0',to_phone_id:'p18-0'}]};
  }
  if (text === 'Link two' || text === 'Generic only') {
    const first = text.split(' ')[0];
    const second = text.split(' ')[1];
    return {text,tokens:[
      {idx:3,text:first,char_start:0,char_end:first.length,phenomena:['linking'],surface_phones:[{id:'p3-0',display:'a'}]},
      {idx:9,text:second,char_start:first.length+1,char_end:text.length,phenomena:[],surface_phones:[{id:'p9-0',display:'b'}]}
    ],links:[{type:genericOnly ? 'linking' : 'glide_j',from_phone_id:'p3-0',to_phone_id:'p9-0'}]};
  }
  return {text,tokens:[{idx:4,text,char_start:0,char_end:text.length,phenomena:[],surface_phones:[{id:'p4-0',display:style}]}],links:[]};
};
const resolveRequest = r => r.resolve(new Response(JSON.stringify({results:r.body.sentences.map(t => data(t,r.body.style,t==='Generic only'))}), {headers:{'content-type':'application/json'}}));
const set = (selector, value) => { const el = $(selector); el.value=value; el.dispatchEvent(new Event('change',{bubbles:true})); };
const navigate = search => { history.pushState(null,'',search); window.dispatchEvent(new PopStateEvent('popstate')); };
try {
  await wait(() => $('#ruleGrid [data-rule-id]'));
  check($('#knowAccent').value === 'en-GB' && $('#sandboxAccent').value === 'en-GB' &&
    $('#sandboxStyle').value === 'casual' && $('#sandboxDisplay').value === 'ipa', 'saved preferences initialize controls');
  $('#ruleGrid [data-rule-id="cv_linking"]').click();
  const initial = await request('First example','casual');
  check(initial.body.accent === 'en-GB', 'generic rule follows top accent');
  check($('#exDisplay').value === 'ipa' && initial.body.display_mode === 'ipa', 'detail examples honor saved IPA preference');
  check([...$('#exStyle').options].map(o => o.value).join(',') === 'careful,natural,casual' && $('#exStyle').value === 'casual', 'three example styles');
  set('#exStyle','careful');
  const old = await request('First example','careful');
  set('#exStyle','natural');
  const fresh = await request('First example','natural');
  resolveRequest(fresh);
  await wait(() => $('#exampleBody .cs-ipa')?.textContent === 'natural');
  resolveRequest(old); resolveRequest(initial); await tick(); await tick();
  check($('#exampleBody .cs-ipa')?.textContent === 'natural', 'stale example responses cannot overwrite latest');

  const rows = () => document.querySelectorAll('#exampleBody .example-row');
  rows()[0].querySelector('[data-play]').click();
  check(rows()[0].classList.contains('is-speaking'), 'first example marked playing');
  rows()[1].querySelector('[data-play]').click();
  check(!rows()[0].classList.contains('is-speaking') && rows()[1].classList.contains('is-speaking'), 'playing switches active row');
  neuralRequests[0]({status:'ready'}); await tick();
  check(ttsAudio.playCount === 0, 'cancelled neural readiness cannot start playback');
  neuralRequests[1]({status:'ready'}); await tick();
  check(ttsAudio.playCount === 1, 'new playback starts');
  const oldEnd = ttsAudio.onended;
  rows()[0].querySelector('[data-play]').click();
  neuralRequests[2]({status:'ready'}); await tick();
  oldEnd();
  check(rows()[0].classList.contains('is-speaking'), 'stale audio callback cannot clear newer playback');
  ttsAudio.onended();
  check(!rows()[0].classList.contains('is-speaking'), 'audio end clears active row');
  rows()[1].querySelector('[data-play]').click();
  neuralRequests[3]({status:'error'}); await tick();
  check(spoken.length === 1, 'unavailable neural playback falls back to system speech');
  spoken[0].onend();
  check(!rows()[1].classList.contains('is-speaking'), 'system speech end clears active row');

  $('#backToCatalog').click();
  check(!$('#ruleCatalog').hidden && $('#ruleDetail').hidden && !new URL(location.href).searchParams.has('rule'), 'catalog return resets view and URL');
  history.back(); await wait(() => !$('#ruleDetail').hidden);
  history.forward(); await wait(() => $('#ruleDetail').hidden && !$('#ruleCatalog').hidden);
  navigate('?tab=catalog&rule=cv_linking');
  check(!$('#ruleDetail').hidden, 'deep link opens detail');
  navigate('?tab=catalog');
  check($('#ruleDetail').hidden && !$('#ruleCatalog').hidden, 'popstate restores catalog');
  $('#categoryFilter [data-cat-filter="other"]').click();
  navigate('?tab=catalog&rule=cv_linking');
  $('#nextRule').click();
  check(new URL(location.href).searchParams.get('rule') === 'glide_j', 'neighbor navigation falls back to all rules');

  $('[data-know-tab="sandbox"]').click();
  const stale = await request('Old sample','casual');
  $('#sandboxInput').value='Link two'; $('#sandboxGo').click();
  const latest = await request('Link two','casual'); resolveRequest(latest);
  await wait(() => $('#sandboxStage .cs-token'));
  resolveRequest(stale); await tick(); await tick();
  check($('#sandboxStage .cs-word').textContent === 'Link', 'stale sandbox response ignored');
  check(!$('#sandboxHits [data-hit="cv_linking"]') && $('#sandboxHits [data-hit="glide_j"]'), 'specific links suppress duplicate generic hit');
  $('#sandboxHits [data-hit="glide_j"]').click();
  check($('#sandboxStage .cs-token[data-cs-token="3"]').classList.contains('is-highlighted') &&
    $('#sandboxStage .cs-token[data-cs-token="9"]').classList.contains('is-highlighted'), 'both indexed link endpoints highlighted');
  set('#sandboxStyle','natural');
  const styleReq = await request('Link two','natural'); resolveRequest(styleReq);
  await wait(() => $('#sandboxStage .cs-token'));
  set('#knowAccent','en-US');
  const accentReq = await request('Link two','natural');
  await wait(() => requests.some(r => r.body.sentences.includes('Link two') && r.body.accent === 'en-US'));
  check($('#sandboxAccent').value === 'en-US', 'top accent synchronizes sandbox');
  resolveRequest(requests.find(r => r.body.sentences.includes('Link two') && r.body.accent === 'en-US'));
  $('#sandboxInput').value='Generic only'; $('#sandboxGo').click();
  const generic = await request('Generic only','natural'); resolveRequest(generic);
  await wait(() => $('#sandboxHits [data-hit="cv_linking"]'));
  $('#sandboxInput').value='Mix rules Test here'; $('#sandboxGo').click();
  const mixed = await request('Mix rules Test here','natural'); resolveRequest(mixed);
  await wait(() => $('#sandboxHits [data-hit="linking_r"]'));
  check($('#sandboxHits [data-hit="cv_linking"]'), 'explicit cv_linking survives alongside linking_r');
  $('#sandboxHits [data-hit="cv_linking"]').click();
  check(!$('#sandboxStage .cs-token[data-cs-token="3"]').classList.contains('is-highlighted') &&
    !$('#sandboxStage .cs-token[data-cs-token="9"]').classList.contains('is-highlighted') &&
    $('#sandboxStage .cs-token[data-cs-token="12"]').classList.contains('is-highlighted') &&
    $('#sandboxStage .cs-token[data-cs-token="18"]').classList.contains('is-highlighted'), 'only CV endpoints highlighted');
  $('#sandboxHits [data-hit="linking_r"]').click();
  check($('#sandboxStage .cs-token[data-cs-token="3"]').classList.contains('is-highlighted') &&
    $('#sandboxStage .cs-token[data-cs-token="9"]').classList.contains('is-highlighted') &&
    !$('#sandboxStage .cs-token[data-cs-token="12"]').classList.contains('is-highlighted') &&
    !$('#sandboxStage .cs-token[data-cs-token="18"]').classList.contains('is-highlighted'), 'only linking R endpoints highlighted');
  localStorage.removeItem('csDisplay');
  navigate('?tab=catalog&rule=other');
  check($('#exDisplay').value === 'learner', 'detail examples default to learner without a saved preference');
  out.textContent='PASS';
} catch (error) { out.textContent='FAIL: ' + error.message; }
</script>'''


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_knowledge_page_navigation_speech_and_async_requests(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route.startswith('/static/'):
                file = STATIC / route.removeprefix('/static/')
                if not file.is_file():
                    self.send_error(404)
                    return
                body = file.read_bytes()
                content_type = 'text/css' if file.suffix == '.css' else 'application/javascript'
            else:
                page = (STATIC / 'knowledge.html').read_text(encoding='utf-8')
                page = page.replace('<script src="/static/common.js"></script>', PREPARE)
                body = page.replace('</body>', CHECK + '</body>').encode()
                content_type = 'text/html; charset=utf-8'
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    syntax = subprocess.run(['node', '--check', '--input-type=module'],
        input=CHECK.split('>', 3)[3].rsplit('</script>', 1)[0], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr

    httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, '--headless=new', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
            f'--user-data-dir={tmp_path / "profile"}', '--virtual-time-budget=15000', '--dump-dom',
            f'http://127.0.0.1:{httpd.server_port}/knowledge?tab=catalog',
        ], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30, check=True)
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
    match = re.search(r'<output id="knowledge-test">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == 'PASS', match.group(1) if match else result.stderr
