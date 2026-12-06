import shutil
import socket
import subprocess
import time

import pytest

from echoloop import server
from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER
from test_modern_frontend import live_modern

NODE = shutil.which("node")


@pytest.fixture
def search_app(live_modern, monkeypatch):
    def fake_search(query, scope, limit):
        if query == "slow":
            time.sleep(0.9)
        if query == "empty":
            return {"total": 0, "counts": {}, "results": []}
        result = {
            "type": "video" if scope == "video" else "vocab",
            "title": f"{query} title",
            "text": f"A {query} example",
            "zh": "中文释义",
            "status": "learning",
            "href": "/player/demo?t=5" if scope == "video" else "/vocab",
        }
        return {
            "total": 2, "counts": {"vocab": 1, "video": 1},
            "results": [result, {"title": "unsafe", "href": "//example.invalid/path"}],
        }

    monkeypatch.setattr(server.search, "search_all", fake_search)
    return live_modern


SEARCH_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  const setQuery = text => evaluate(`(()=>{const el=document.querySelector('[role=combobox]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${JSON.stringify(text)});el.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await wait("!!document.querySelector('.modern-search-trigger')");
  await evaluate("localStorage.setItem('searchHistory',JSON.stringify(['previous']));document.querySelector('.brand').focus();window.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true}))");
  await wait("document.querySelector('[role=dialog] [role=combobox]')===document.activeElement");
  await check("document.querySelector('.modern-search-history').textContent.includes('previous')", "recent history");
  await setQuery('alpha');
  await wait("document.querySelectorAll('.modern-search-result').length===1 && document.querySelector('.modern-search-result').textContent.includes('alpha')");
  await check("document.querySelectorAll('.modern-search-result').length===1 && !!document.querySelector('.modern-search-result mark')", "unsafe result or missing highlight");
  await check("document.querySelector('.modern-search-filters button').textContent.includes('2')", "all-scope count");
  await pause(400);
  require('node:fs').writeFileSync(process.argv[6],Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await evaluate("document.querySelector('[role=combobox]').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))");
  await check("document.querySelector('[role=combobox]').getAttribute('aria-activedescendant')==='modern-search-result-0'", "keyboard selection");
  await evaluate("document.addEventListener('click',e=>{if(e.target.closest('.modern-search-result'))e.preventDefault()},true);document.querySelector('[role=combobox]').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))");
  await wait("!document.querySelector('[role=dialog]')");
  await check("JSON.parse(localStorage.getItem('searchHistory'))[0]==='alpha'", "selected query saved");
  await check("document.activeElement.classList.contains('brand')", "focus restored");
  await evaluate("document.querySelector('.modern-search-trigger').click()");
  await wait("!!document.querySelector('[role=dialog]')");
  await evaluate("Array.from(document.querySelectorAll('.modern-search-history button')).find(b=>b.textContent==='alpha').click()");
  await wait("document.querySelector('.modern-search-result')?.textContent.includes('alpha')");
  await evaluate("Array.from(document.querySelectorAll('.modern-search-filters button')).find(b=>b.textContent.includes('视频')).click()");
  await wait("document.querySelector('.modern-search-result')?.getAttribute('href')==='#/player/demo?t=5'");
  await setQuery('empty');
  await wait("document.querySelector('[role=status]')?.textContent.includes('没有找到')");
  await setQuery('slow');
  await pause(300);
  await setQuery('fast');
  await wait("document.querySelector('.modern-search-result')?.textContent.includes('fast')");
  await pause(1100);
  await check("document.querySelector('.modern-search-result')?.textContent.includes('fast')", "stale search overwrote newer results");
  await evaluate("window.searchFetch=window.fetch;window.failSearch=true;window.fetch=(url,...args)=>{if(window.failSearch&&String(url).includes('/api/search?')&&String(url).includes('q=broken')){window.failSearch=false;return Promise.resolve(new Response('{}',{status:503}))}return window.searchFetch(url,...args)}");
  await setQuery('broken');
  await wait("document.querySelector('[role=status]')?.textContent.includes('搜索失败')");
  await evaluate("Array.from(document.querySelectorAll('[role=dialog] button')).find(b=>b.textContent==='重试').click()");
  await wait("document.querySelector('.modern-search-result')?.textContent.includes('broken')");
  await evaluate("document.querySelector('[role=combobox]').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await wait("!document.querySelector('[role=dialog]')");
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await evaluate("document.querySelector('.modern-search-trigger').click()");
  await wait("!!document.querySelector('[role=dialog]')");
  await check("(()=>{const r=document.querySelector('[role=dialog]').getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1})()", "mobile dialog overflow");
  await pause(400);
  require('node:fs').writeFileSync(process.argv[5],Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await evaluate("Array.from(document.querySelectorAll('.modern-search-history button')).find(b=>b.textContent.includes('清除')).click()");
  await check("!localStorage.getItem('searchHistory')", "clear history");
  await evaluate("document.querySelector('[aria-label=关闭搜索]').click()");
  await wait("!document.querySelector('[role=dialog]')");
  await evaluate("(async()=>{await fetch('/api/language',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ui:'en',native:'zh-CN'})});window.dispatchEvent(new Event('echoloop-language'))})()");
  await pause(300);
  await check("document.querySelector('.modern-search-trigger').textContent.includes('搜索')", "modern UI must stay Simplified Chinese");
  await evaluate("document.querySelector('.modern-search-trigger').click()");
  await wait("document.querySelector('[role=dialog] [role=combobox]')?.getAttribute('aria-label')==='搜索内容'");
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_global_search_interaction(search_app, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", SEARCH_DRIVER, CHROME, str(port), str(tmp_path / "search-cdp"), search_app + "/modern/",
         str(tmp_path / "search-mobile.png"), str(tmp_path / "search-desktop.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
