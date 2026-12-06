"""Smoke coverage for the opt-in React frontend. Build frontend/ first."""
import json
import shutil
import socket
import subprocess
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import pytest
from bs4 import BeautifulSoup

from echoloop import server, mdx_dictionary, settings, book_catalog, storage, backup, network, asr, tts
from test_knowledge_frontend import STATIC, CHROME
from test_mdx_frontend import SETTINGS_DRIVER

MODERN = STATIC / "modern"


@pytest.fixture
def live_modern(tmp_path, monkeypatch):
    if not (MODERN / "index.html").is_file():
        pytest.skip("Run npm ci and npm run build in frontend first")
    # Isolate language and dashboard data; exercise actual Python HTTP routes.
    monkeypatch.setattr(server.i18n, "LIBRARY_DIR", tmp_path)
    monkeypatch.setattr(server.i18n, "SETTINGS_PATH", tmp_path / "language.json")
    server.i18n.save({"native":"zh-CN","ui":"zh-CN"}, confirmed=True)
    monkeypatch.setattr(server, "home_stats", lambda: {"reviewDue":7,"words":21,"phrases":3,"mistakes":2})
    monkeypatch.setattr(server, "home_recent", lambda: {
        "video":{"title":"Practice video","href":"/player/demo?t=8","percent":40},
        "reading":{"title":"Practice book","author":"作者","href":"/reading/demo","kind":"book","percent":25,
                   "completedChapters":1,"totalChapters":4},
    })
    monkeypatch.setattr(server, "load_vocab", lambda: [])
    monkeypatch.setattr(server, "dictated_counts", lambda: (0,0))
    monkeypatch.setattr(server.placement, "load_profile", lambda: {})
    monkeypatch.setattr(server.placement, "public_profile", lambda _: {"current":5.5,"target":6.5,"vocabSize":3000,"mature":[]})
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(storage, "overview", lambda: {"libraryBytes":0,"articleBytes":0,"videoBytes":0,"videos":[]})
    monkeypatch.setattr(backup, "status", lambda: {"folder":"","keep":10,"last":0,"lastError":"","files":[],"suggestions":[]})
    monkeypatch.setattr(network, "status", lambda _: {"lan":False,"running":False,"needsRestart":False,"ip":None,"url":None,"others":[]})
    monkeypatch.setattr(tts, "status", lambda: {"status":"missing"})
    monkeypatch.setattr(asr, "load_settings", lambda: SimpleNamespace(public=lambda: {
        "engine":"local","model":"auto","provider":"openai","cloudModel":"whisper-1","providers":[],
        "local":{"sizes":{},"target":"base","using":"base","override":"","engine":"faster-whisper","gpu":False,
                 "download":{"status":"idle","size":None}},
    }))
    monkeypatch.setattr(book_catalog, "check_health", lambda: {"checkedAt":"2026-12-03T12:00:00Z","services":[]})
    monkeypatch.setattr(server.goals, "today", lambda *args, **kwargs: {"stage":{"name":"基础"},"stageMode":"auto",
        "quota":{"newWords":8,"listenMin":15,"dictation":3,"readMin":10}})
    monkeypatch.setattr(server.plan, "daily_plan", lambda *args, **kwargs: {
        "streak":3,"stage":{"name":"基础"},
        "goal":{"reason":{"daysLeft":10}},
        "history":[{"date":"2026-12-03","listenMin":12,"readMin":8,"dictate":0,"review":1,"new":0}],
        "tasks":[{"label":"精听视频","href":"/listening","unit":"分钟","done":12,"goal":15,"complete":False}],
    })
    path = tmp_path / "missing.mdx"
    monkeypatch.setattr(mdx_dictionary, "FIXED_LDOCE_PATH", path)
    manager = mdx_dictionary.MdxDictionaryManager()
    manager.configure(mdx_dictionary.fixed_config())
    app = SimpleNamespace(dic=SimpleNamespace(lookup=lambda _: None), pipeline=None, mdx=manager)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


def test_modern_assets_and_legacy_route(live_modern):
    with urlopen(live_modern + "/modern/") as response:
        body = response.read()
        assert body == (MODERN / "index.html").read_bytes()
    soup = BeautifulSoup(body, "html.parser")
    src = soup.select_one("script[type=module]")["src"]
    assert src.startswith("/static/modern/assets/")
    with urlopen(live_modern + src) as response:
        assert "javascript" in response.headers["Content-Type"]
        assert response.read() == (STATIC / src.removeprefix("/static/")).read_bytes()
    with urlopen(live_modern + "/api/settings/dictionaries") as response:
        data = json.load(response)
        assert data["dictionaries"][0]["id"] == "ldoce"
        assert data["dictionaries"][0]["status"] == "missing"
    with urlopen(live_modern + "/") as response:
        assert b'<div id="root"></div>' not in response.read()


def test_modern_ui_has_no_translation_api_consumer(live_modern):
    bundle = b"".join(path.read_bytes() for path in MODERN.glob("assets/index-*.js"))
    assert b"/api/ui-translations" not in bundle


@pytest.mark.skipif(not CHROME, reason="Chrome/Edge unavailable")
@pytest.mark.parametrize("width", [1280, 360])
def test_modern_browser_dictionary_status(live_modern, tmp_path, width):
    result = subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu",
         f"--user-data-dir={tmp_path / ('chrome-' + str(width))}",
         f"--window-size={width},800", "--virtual-time-budget=7000",
         "--dump-dom", live_modern + "/modern/#/settings/data"],
        capture_output=True, encoding="utf-8", errors="replace", timeout=30, check=True,
    )
    soup = BeautifulSoup(result.stdout, "html.parser")
    status = soup.select_one('[data-testid="dictionary-status"]')
    assert status is not None, result.stderr
    assert status.get("data-status") == "missing", status.get_text()
    assert "文件缺失" in status.get_text()
    assert soup.select_one("button[data-slot=button]") is not None
    assert soup.select_one('[data-slot="card"]') is not None
    assert soup.select_one('[data-ink]') is not None
    assert "原版完整设置" in soup.get_text()

NODE = shutil.which("node")
MODERN_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await evaluate("(async()=>{await fetch('/api/language',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ui:'en'})})})()");
  await call('Page.reload');
  await wait("document.querySelector('[data-metric=待复习]')?.textContent === '7 个'");
  await check("document.querySelector('[data-metric=今日学习]').textContent === '20 分钟'", "study minutes");
  await check("document.querySelector('[data-metric=估算词汇量]').textContent === '3000 词'", "vocabulary");
  await check("!!document.querySelector('a[href=\"#/player/demo?t=8\"]')", "resume video");
  await check("!!document.querySelector('a[href=\"#/reader/demo\"]')", "resume book");
  await check("document.querySelector('[data-testid=modern-home]').lang === 'zh-CN' && document.querySelector('[data-testid=modern-home]').dir !== 'rtl'", "UI must stay Simplified Chinese");
  await wait("document.querySelector('.task-row')?.textContent.includes('精听视频')");
  await check("document.querySelector('a[href=\"#/listening\"]') !== null", "new listening route");
  await check("document.querySelector('[data-testid=modern-home]').textContent.includes('作者')", "saved content keeps its native language");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "home overflow");
  await evaluate("location.hash = '#/settings/playback'");
  await wait("!!document.querySelector('#pref-speed')");
  await evaluate("const s = document.querySelector('#pref-speed'); s.value='1.25'; s.dispatchEvent(new Event('change',{bubbles:true}));");
  await wait("localStorage.getItem('speed') === '1.25'");
  await evaluate("document.querySelector('#pref-loop').click()");
  await wait("localStorage.getItem('loop') === '1'");
  await call('Page.reload');
  await wait("document.querySelector('#pref-speed')?.value === '1.25' && document.querySelector('#pref-loop')?.checked");
  await evaluate("location.hash = '#/settings/appearance'");
  await wait("!!document.querySelector('#native')");
  await check("!document.querySelector('#ui') && !document.querySelector('#separate-ui')", "UI language controls must be absent");
  await evaluate("const native = document.querySelector('#native'); native.value='ja'; native.dispatchEvent(new Event('change',{bubbles:true}));");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='保存翻译语言').click()");
  await wait("Array.from(document.querySelectorAll('[role=status]')).some(el=>el.textContent.includes('已保存'))");
  await wait("(async()=>{const l=await (await fetch('/api/language')).json();return l.native==='ja';})()");
  await check("(async()=>{const l=await (await fetch('/api/language')).json();return l.ui==='en';})()", "saving translation language must not change UI language");
  await evaluate("location.hash = '#/settings/data'");
  await wait("document.querySelector('[data-testid=dictionary-status]')?.dataset.status === 'missing'");
  await check("!document.querySelector('#dictionary input, #dictionary select')", "dictionary controls");
  await evaluate("location.hash = '#/settings/services'");
  await wait("document.querySelector('.usage-grid')?.textContent.includes('今天')");
  await check("document.querySelectorAll('.usage-cell').length === 3", "usage summary cells");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "services overflow");
  await evaluate("location.hash = '#/home'");
  await wait("document.querySelector('[data-testid=modern-home]')?.lang === 'zh-CN' && document.querySelector('[data-metric=待复习]')?.textContent === '7 个'");
  await check("document.querySelector('[data-metric=今日学习]').textContent === '20 分钟'", "Chinese UI after stored ui=en");
  await check("document.querySelector('[data-testid=modern-home]').textContent.includes('阶段：基础')", "Chinese plan data");
  await evaluate("window.originalFetch=window.fetch; window.failHome=true; window.fetch=(url,...args)=>{if(window.failHome && String(url)==='/api/home'){window.failHome=false;return Promise.reject(Error('offline'));}return window.originalFetch(url,...args)};window.dispatchEvent(new Event('focus'))");
  await wait("!!document.querySelector('[role=alert] button')");
  await check("document.querySelector('[data-metric=待复习]').textContent === '—'", "missing data must not become zero");
  await evaluate("document.querySelector('[role=alert] button').click()");
  await wait("document.querySelector('[data-metric=待复习]')?.textContent === '7 个'");
  await wait("document.querySelector('.task-row bdi')?.dir === 'ltr'");
  await check("document.querySelector('[data-testid=modern-home] header bdi')?.dir === 'ltr'", "score direction");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "home overflow");
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_modern_home_and_shared_settings(live_modern, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    result=subprocess.run([NODE,"-e",MODERN_DRIVER,CHROME,str(port),str(tmp_path/"modern-cdp"),live_modern+"/modern/"],
                          capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=35)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout


STUDY_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await wait("document.querySelector('#pref-csAccent') && !document.querySelector('#pref-csAccent').disabled");
  await check("document.querySelector('#pref-csAccent').value === 'en-GB'", "server preference did not initialize");
  await check("document.body.textContent.includes('现在 5.5 分') && document.body.textContent.includes('每天 8 个新词')", "missing learning summary");
  await evaluate("window.originalFetch = window.fetch; window.fetch = (url, options) => url === '/api/settings' && options?.method === 'POST' ? Promise.resolve(Response.json({error:'模拟故障'}, {status:503})) : window.originalFetch(url, options)");
  await evaluate("(()=>{const s=document.querySelector('#pref-csStyle'); s.value='casual'; s.dispatchEvent(new Event('change',{bubbles:true}));})()");
  await wait("document.querySelector('[role=alert]')?.textContent.includes('模拟故障')");
  await check("localStorage.getItem('csStyle') === 'casual'", "local preference not saved");
  await evaluate("window.fetch=window.originalFetch; Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='重试同步').click()");
  await wait("document.querySelector('[role=status]')?.textContent.includes('已保存')");
  await check("(async()=>{const s=await (await fetch('/api/settings')).json();return s.csStyle==='casual' && s.csAccent==='en-GB';})()", "server preference not saved");
  await call('Page.reload');
  await wait("document.querySelector('#pref-csStyle')?.value === 'casual' && !document.querySelector('#pref-csStyle').disabled");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "study settings overflow");
  await call('Emulation.setDeviceMetricsOverride',{width:320,height:480,deviceScaleFactor:1,mobile:true});
  await check("(()=>{const s=document.querySelector('#pref-csDisplay'), c=document.createElement('canvas').getContext('2d'); c.font=getComputedStyle(s).font; return s.clientWidth >= c.measureText(s.selectedOptions[0].textContent).width+30;})()", "selected option is clipped");
  await evaluate("(()=>{const a=document.querySelector('a[href=\"#/settings/appearance\"]');a.scrollIntoView({block:'center'});a.focus();a.click();})()");
  await wait("document.querySelector('a[href=\"#/settings/appearance\"]').getAttribute('aria-current') === 'page'");
  await check("(()=>{const a=document.activeElement,r=a.getBoundingClientRect();return a.getAttribute('href')==='#/settings/appearance' && r.top>=0 && r.bottom<=innerHeight;})()", "settings navigation lost visible focus");
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_modern_study_preferences_sync_and_retry(live_modern, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    settings.save_settings({"csAccent": "en-GB"})
    monkeypatch.setattr(server.goals, "today", lambda: {
        "stage": {"name": "基础"}, "stageMode": "auto",
        "quota": {"newWords": 8, "listenMin": 15, "dictation": 3, "readMin": 10},
    })
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", STUDY_DRIVER, CHROME, str(port), str(tmp_path / "study-cdp"), live_modern + "/modern/#/settings/study"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
    assert settings.load_settings().cs_style == "casual"


METADATA_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await wait("document.body.textContent.includes('测试书目源') && document.body.textContent.includes('可用')");
  await wait("document.querySelector('#asr-provider') || document.body.textContent.includes('语音识别')");
  await evaluate("window.originalFetch=window.fetch; window.asrRefresh=0; window.fetch=(url, options)=>{if(url==='/api/asr') window.asrRefresh++; return window.originalFetch(url, options)}; window.dispatchEvent(new Event('providerschange'))");
  await wait("window.asrRefresh > 0");
  await check("JSON.parse(localStorage.getItem('echoloop.metadataServices.lastHealth')).services[0].provider === 'test'", "health cache missing");
  await evaluate("document.querySelector('#metadata-auto').click()");
  await check("localStorage.getItem('echoloop.metadataServices.autoCheck') === '0'", "auto preference not saved");
  await call('Page.reload');
  await wait("document.querySelector('#metadata-auto') && document.body.textContent.includes('测试书目源')");
  await check("!document.querySelector('#metadata-auto').checked", "auto preference not restored");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='立即检查全部').click()");
  await wait("Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='立即检查全部' && !b.disabled)");
  await call('Emulation.setDeviceMetricsOverride',{width:320,height:640,deviceScaleFactor:1,mobile:true});
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "metadata settings overflow");
  const servicesScreenshot = await call('Page.captureScreenshot', {format:'png', captureBeyondViewport:true});
  require('node:fs').writeFileSync(process.argv[5], Buffer.from(servicesScreenshot.data, 'base64'));
  await evaluate("location.hash = '#/settings/data'");
  await wait("document.body.textContent.includes('存储空间')");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "data settings overflow");
  const dataScreenshot = await call('Page.captureScreenshot', {format:'png', captureBeyondViewport:true});
  require('node:fs').writeFileSync(process.argv[6], Buffer.from(dataScreenshot.data, 'base64'));
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_modern_metadata_health_and_preferences(live_modern, tmp_path, monkeypatch):
    monkeypatch.setattr(book_catalog, "check_health", lambda: {
        "checkedAt": "2026-12-03T12:00:00Z",
        "services": [{"provider": "test", "name": "测试书目源", "role": "primary",
                      "status": "available", "elapsedMs": 18, "httpStatus": 200}],
    })
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", METADATA_DRIVER, CHROME, str(port), str(tmp_path / "metadata-cdp"), live_modern + "/modern/#/settings/services",
         str(tmp_path / "integrated-services.png"), str(tmp_path / "integrated-data.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
