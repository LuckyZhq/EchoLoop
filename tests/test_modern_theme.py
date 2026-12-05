import shutil
import socket
import subprocess

import pytest

from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER
from test_modern_frontend import live_modern

NODE = shutil.which("node")

THEME_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await wait("!!document.querySelector('#pref-appearance') && !!document.querySelector('#pref-colorScheme')");
  await evaluate("(()=>{for(const [id,value] of [['appearance','dark'],['colorScheme','slate']]){const s=document.querySelector('#pref-'+id);s.value=value;s.dispatchEvent(new Event('change',{bubbles:true}));}})()");
  await wait("document.documentElement.dataset.echoTheme === 'dark' && document.documentElement.dataset.echoPalette === 'slate'");
  await check("localStorage.getItem('appearance') === 'dark' && localStorage.getItem('colorScheme') === 'slate'", "theme preferences were not saved");
  await call('Page.reload');
  await wait("document.querySelector('#pref-appearance')?.value === 'dark' && document.documentElement.dataset.echoTheme === 'dark'");
  await call('Page.navigate',{url:process.argv[4].split('/modern/')[0]+'/settings'});
  await wait("document.documentElement.dataset.theme === 'dark' && document.documentElement.dataset.palette === 'slate'");
  await evaluate("localStorage.setItem('appearance','light');localStorage.setItem('colorScheme','emerald');location.href='/modern/#/settings/appearance'");
  await wait("document.querySelector('#pref-appearance')?.value === 'light' && document.documentElement.dataset.echoTheme === 'light' && document.documentElement.dataset.echoPalette === 'emerald'");
  await evaluate("localStorage.setItem('appearance','dark');window.dispatchEvent(new StorageEvent('storage',{key:'appearance',newValue:'dark'}))");
  await wait("document.querySelector('#pref-appearance')?.value === 'dark' && document.documentElement.dataset.echoTheme === 'dark'");
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_theme_preferences_are_shared_between_frontends(live_modern, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", THEME_DRIVER, CHROME, str(port), str(tmp_path / "theme-cdp"),
         live_modern + "/modern/#/settings/appearance"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
