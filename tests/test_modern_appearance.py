"""Browser coverage for the shared appearance preferences."""
import socket
import subprocess

import pytest

from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER
from test_modern_frontend import NODE, live_modern


APPEARANCE_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  const setSelect = async (id, value) => {
    await evaluate(`(()=>{const control=document.querySelector('#${id}');control.value='${value}';control.dispatchEvent(new Event('change',{bubbles:true}))})()`);
  };
  await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:'light'}]});
  await wait("!!document.querySelector('#pref-appearance')");
  await evaluate("localStorage.setItem('appearance','light');localStorage.setItem('colorScheme','slate');localStorage.setItem('readingFont','book');localStorage.setItem('echoloop-modern-theme','sepia')");
  await call('Page.reload');
  await wait("document.querySelector('#pref-appearance')?.value==='light' && document.documentElement.dataset.echoPalette==='slate'");
  await check("document.documentElement.dataset.echoTheme==='light' && document.querySelector('#pref-colorScheme').value==='slate'", "existing preferences not applied");
  await check("localStorage.getItem('echoloop-modern-theme')==='sepia' && localStorage.getItem('readingFont')==='book'", "unrelated preferences changed");
  await setSelect('pref-appearance','dark');
  await setSelect('pref-colorScheme','plum');
  await wait("document.documentElement.dataset.echoTheme==='dark' && document.documentElement.dataset.echoPalette==='plum'");
  await call('Page.navigate',{url:new URL('/settings/appearance',url).href});
  await wait("document.querySelector('#theme')?.value==='dark' && document.querySelector('#colorSchemeGroup [data-value=plum]')?.getAttribute('aria-pressed')==='true'");
  await setSelect('theme','light');
  await evaluate("document.querySelector('#colorSchemeGroup [data-value=emerald]').click()");
  await check("localStorage.getItem('appearance')==='light' && localStorage.getItem('colorScheme')==='emerald'", "legacy preferences not saved");
  await call('Page.navigate',{url});
  await wait("document.querySelector('#pref-appearance')?.value==='light' && document.documentElement.dataset.echoPalette==='emerald'");
  await check("document.querySelector('#pref-colorScheme').value==='emerald'", "legacy color not restored");
  for (const theme of ['light','dark']) {
    await setSelect('pref-appearance',theme);
    const markers = new Set();
    for (const palette of ['ink','slate','emerald','amber','plum']) {
      await setSelect('pref-colorScheme',palette);
      await wait(`document.documentElement.dataset.echoTheme==='${theme}' && document.documentElement.dataset.echoPalette==='${palette}'`);
      markers.add(await evaluate("getComputedStyle(document.documentElement).getPropertyValue('--ll-marker').trim()"));
    }
    if (markers.size !== 5) throw Error('palettes do not have distinct ' + theme + ' colors');
  }
  await setSelect('pref-eyeCarePalette','sepia');
  await check("localStorage.getItem('eyeCarePalette')==='sepia' && document.documentElement.dataset.echoTheme==='dark' && document.documentElement.dataset.echoPalette==='plum'", "reading eye care affected global theme");
  await setSelect('pref-appearance','system');
  await wait("document.documentElement.dataset.echoTheme==='light'");
  await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:'dark'}]});
  await wait("document.documentElement.dataset.echoTheme==='dark'");
  await setSelect('pref-appearance','light');
  await wait("document.documentElement.dataset.echoTheme==='light'");
  await check("localStorage.getItem('appearance')==='light'", "explicit theme not saved");
  await evaluate("window.savedSetItem=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new DOMException('blocked','SecurityError')}");
  await setSelect('pref-appearance','dark');
  await wait("!!document.querySelector('#pref-appearance').closest('.preference-row').querySelector('[role=alert]')");
  await check("document.querySelector('#pref-appearance').value==='light' && document.documentElement.dataset.echoTheme==='light' && localStorage.getItem('appearance')==='light'", "unsaved preference applied");
  await evaluate("Storage.prototype.setItem=window.savedSetItem");
  await check("document.documentElement.scrollWidth<=innerWidth+1", "mobile overflow");
  await evaluate("document.querySelector('#pref-appearance').focus()");
  await call('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
  await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
  await call('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9,modifiers:8});
  await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9,modifiers:8});
  await pause(80);
  await check("document.activeElement.id==='pref-appearance' && document.activeElement.matches(':focus-visible')", "keyboard focus missing");
  const fs=require('node:fs');
  fs.writeFileSync(process.argv[5],Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await call('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
  await setSelect('pref-appearance','dark');
  await wait("document.documentElement.dataset.echoTheme==='dark'");
  await check("document.documentElement.scrollWidth<=innerWidth+1", "desktop overflow");
  fs.writeFileSync(process.argv[6],Buffer.from((await call('Page.captureScreenshot',{format:'png'})).data,'base64'));
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_shared_appearance_and_themes(live_modern, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", APPEARANCE_DRIVER, CHROME, str(port), str(tmp_path / "appearance-cdp"),
         live_modern + "/modern/#/settings/appearance", str(tmp_path / "mobile.png"),
         str(tmp_path / "desktop.png")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
