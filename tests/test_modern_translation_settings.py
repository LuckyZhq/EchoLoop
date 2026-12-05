"""Isolated browser coverage for the React translation settings component."""
import socket
import subprocess
from pathlib import Path

import pytest

from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER, _node_with_websocket


FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
NODE = _node_with_websocket()

SERVER = r"""
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import path from 'node:path';

const entry = `
import React from 'react';
import { createRoot } from 'react-dom/client';
import { InkProvider } from '/src/lib/ink/react';
import { TranslationSettings } from '/src/features/settings/TranslationSettings';
import '/src/styles/looseleaf.css';
import '/src/styles/echoloop.css';

const initial = {
  engine: 'api', provider: 'deepseek', proxy: '',
  providers: [
    {id:'deepseek', name:'DeepSeek', baseUrl:'https://deepseek.invalid/v1', model:'deepseek-chat', hasSavedModel:true, hasApiKey:true, console:''},
    {id:'openai', name:'OpenAI', baseUrl:'https://openai.invalid/v1', model:'gpt-test', hasSavedModel:false, hasApiKey:false, console:''},
    {id:'custom', name:'自定义', baseUrl:'', model:'', hasSavedModel:false, hasApiKey:false, console:''}
  ]
};
const state = window.fixture = {
  settings: structuredClone(initial), requests: [], aborted: [], pending: [],
  hold: '', fail: '', failText: '', invalidModels: false
};
const json = (value, status = 200) => new Response(JSON.stringify(value), {
  status, headers: {'Content-Type':'application/json'}
});
window.fetch = (url, options = {}) => {
  const endpoint = String(url);
  if (!['/api/settings', '/api/settings/models', '/api/settings/test', '/api/settings/proxy'].includes(endpoint))
    throw Error('Unexpected request blocked');
  const body = options.body ? JSON.parse(options.body) : {};
  state.requests.push({endpoint, body});
  return new Promise((resolve, reject) => {
    const abort = () => {
      state.aborted.push(endpoint);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    if (options.signal?.aborted) return abort();
    options.signal?.addEventListener('abort', abort, {once:true});
    const complete = () => {
      if (options.signal?.aborted) return;
      if (state.fail === endpoint) {
        state.fail = '';
        resolve(json({error:state.failText || '模拟错误'}, 400));
        return;
      }
      if (endpoint === '/api/settings/models') {
        resolve(json(state.invalidModels ? {} : {models:[{id:'alpha', name:'Alpha'},{id:'beta', name:'Beta'}]}));
      } else if (endpoint === '/api/settings/test') {
        resolve(json({ok:true}));
      } else {
        if (endpoint === '/api/settings/proxy') state.settings.proxy = body.proxy;
        if (endpoint === '/api/settings' && options.method === 'POST') {
          if (body.engine === 'local') state.settings.engine = 'local';
          if (body.engine === 'api') {
            const item = state.settings.providers.find(provider => provider.id === body.provider);
            if (body.baseUrl !== undefined) {
              const sameAddress = item.baseUrl.replace(/\\/+$/, '') === body.baseUrl.trim().replace(/\\/+$/, '');
              item.hasApiKey = body.clearKey ? false : !!body.apiKey || (sameAddress && item.hasApiKey);
              item.baseUrl = body.baseUrl.trim().replace(/\\/+$/, '');
              item.model = body.model.trim();
              item.hasSavedModel = !!item.model;
            } else if (body.model) item.model = body.model;
            if (!body.keepActive) {
              state.settings.engine = 'api';
              state.settings.provider = body.provider;
            }
          }
        }
        resolve(json(structuredClone(state.settings)));
      }
    };
    if (state.hold === endpoint) state.pending.push(complete);
    else complete();
  });
};
const root = createRoot(document.getElementById('root'));
window.mount = () => root.render(React.createElement(InkProvider, {density:'calm'},
  React.createElement('main', {className:'notebook-main'}, React.createElement(TranslationSettings))));
window.unmount = () => root.render(null);
window.mount();
`;

const fixture = {
  name: 'isolated-translation-fixture',
  resolveId(id) { if (id === '/__translation_test__.jsx') return '\0translation-test.jsx'; },
  load(id) { if (id === '\0translation-test.jsx') return entry; },
  configureServer(server) {
    server.middlewares.use((request, response, next) => {
      if (request.url.split('?')[0] !== '/__translation_test__') return next();
      response.setHeader('Content-Type', 'text/html; charset=utf-8');
      response.end('<!doctype html><html lang="zh-CN"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><div id="root"></div><script type="module">import RefreshRuntime from "/@react-refresh"; RefreshRuntime.injectIntoGlobalHook(window); window.$RefreshReg$=()=>{}; window.$RefreshSig$=()=>type=>type; window.__vite_plugin_react_preamble_installed__=true;</script><script type="module" src="/__translation_test__.jsx"></script></html>');
    });
  }
};
const server = await createServer({
  configFile:false, logLevel:'silent', plugins:[fixture, react(), tailwindcss()],
  resolve:{alias:{'@':path.resolve('src')}},
  server:{host:'127.0.0.1', port:0, strictPort:false}
});
await server.listen();
console.log('READY ' + server.httpServer.address().port);
"""

DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0].replace(
    "width:360,height:800,deviceScaleFactor:1,mobile:true",
    "width:Number(process.argv[5]),height:800,deviceScaleFactor:1,mobile:Number(process.argv[5])<600",
) + r"""
  const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const fill = (selector, value) => evaluate(`(() => {
    const el=document.querySelector(${JSON.stringify(selector)});
    const prototype=el.tagName==='SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype,'value').set.call(el,${JSON.stringify(value)});
    el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));
  })()`);
  await wait("document.querySelector('input[value=deepseek]')?.checked");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "initial layout overflow");
  await click('input[value=openai]');
  await wait("!!document.querySelector('input[type=password]')");
  await check("document.querySelector('input[type=password]').value === ''", "saved key was exposed");
  await evaluate("fixture.hold='/api/settings/models'");
  await fill('input[type=password]', 'dummy-key-only');
  await wait("fixture.requests.some(r=>r.endpoint==='/api/settings/models' && r.body.apiKey==='dummy-key-only')");
  await fill('input[type=url]', 'https://other.invalid/v1');
  await wait("fixture.aborted.includes('/api/settings/models')");
  await check("document.querySelector('input[type=password]').value === ''", "changing address retained the typed key");
  await evaluate("fixture.hold=''; fixture.invalidModels=true");
  await fill('input[type=password]', 'dummy-key-only');
  await wait("document.body.textContent.includes('模型列表格式无效')");
  await evaluate("fixture.invalidModels=false; Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='获取模型').click()");
  await wait("!!document.querySelector('select[aria-label=\"从获取的模型中选择\"]')");
  await fill('select[aria-label="从获取的模型中选择"]', 'beta');
  await check("document.querySelector('input[id$=\"-model\"]').value === 'beta'", "model selection");
  await evaluate("fixture.fail='/api/settings/test'; fixture.failText='模拟错误 dummy-key-only'");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='测试连接').click()");
  await wait("document.querySelector('[role=alert]')?.textContent.includes('模拟错误')");
  await check("!document.querySelector('[role=alert]').textContent.includes('dummy-key-only')", "error exposed key");
  await evaluate("fixture.hold='/api/settings/test'");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='测试连接').click()");
  await wait("document.querySelector('fieldset[disabled]') !== null");
  await check("document.querySelector('input[value=local]').matches(':disabled')", "controls enabled during test");
  await evaluate("fixture.hold=''; fixture.pending.pop()()");
  await wait("document.body.textContent.includes('连接成功')");
  await evaluate("Array.from(document.querySelectorAll('label')).find(l=>l.textContent.includes('仅保存此服务商')).querySelector('input').click()");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='保存 API 设置').click()");
  await wait("document.body.textContent.includes('当前翻译服务商不变')");
  await check("fixture.settings.provider==='deepseek' && fixture.settings.providers[1].hasApiKey", "keep-active save");
  await check("fixture.requests.some(r=>r.endpoint==='/api/settings' && r.body.keepActive && r.body.apiKey==='dummy-key-only' && r.body.model==='beta')", "save payload");
  await check("!JSON.stringify(localStorage).includes('dummy-key-only') && !JSON.stringify(sessionStorage).includes('dummy-key-only')", "key stored in browser storage");
  await click('input[value=local]');
  await wait("fixture.settings.engine==='local'");
  await click('input[value=openai]');
  await wait("fixture.settings.engine==='api' && fixture.settings.provider==='openai'");
  await evaluate("Array.from(document.querySelectorAll('label')).find(l=>l.textContent.includes('OpenAI')).parentElement.querySelector('button').click()");
  await wait("!!document.querySelector('input[type=password]')");
  await wait("fixture.requests.some(r=>r.endpoint==='/api/settings/models' && r.body.provider==='openai' && r.body.apiKey==='')");
  await evaluate("Array.from(document.querySelectorAll('label')).find(l=>l.textContent.includes('移除已保存的密钥')).querySelector('input').click()");
  await check("document.querySelector('input[type=password]').disabled", "clear-key control");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='保存 API 设置').click()");
  await wait("!fixture.settings.providers[1].hasApiKey");
  await fill('select[id$="-proxy-mode"]', 'custom');
  await fill('input[id$="-proxy-url"]', 'http://127.0.0.1:7897');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='保存代理').click()");
  await wait("fixture.settings.proxy==='http://127.0.0.1:7897'");
  await check("document.body.textContent.includes('代理设置已保存')", "proxy save feedback");
  await check("document.documentElement.scrollWidth <= innerWidth + 1", "edited layout overflow");
  await evaluate("Array.from(document.querySelectorAll('label')).find(l=>l.textContent.includes('OpenAI')).parentElement.querySelector('button').click()");
  await fill('input[type=password]', 'dummy-key-only');
  await evaluate("fixture.hold='/api/settings/test'");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='测试连接').click()");
  await wait("document.querySelector('fieldset[disabled]') !== null");
  await evaluate("window.unmount()");
  await wait("fixture.aborted.includes('/api/settings/test')");
  await evaluate("fixture.hold=''; fixture.fail='/api/settings'; fixture.failText='模拟读取失败'; window.mount()");
  await wait("document.querySelector('[role=alert]')?.textContent.includes('模拟读取失败')");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='重试').click()");
  await wait("!!document.querySelector('input[value=local]')");
  await check("fixture.requests.every(r=>r.endpoint.startsWith('/api/settings'))", "unexpected endpoint");
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.fixture
def translation_fixture():
    if not NODE or not (FRONTEND / "node_modules" / "vite").is_dir():
        pytest.skip("Node and installed frontend dependencies required")
    process = subprocess.Popen(
        [NODE, "--input-type=module", "-e", SERVER], cwd=FRONTEND,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
    )
    try:
        line = process.stdout.readline().strip()
        assert line.startswith("READY "), process.stderr.read() if process.poll() is not None else line
        yield f"http://127.0.0.1:{int(line.split()[1])}/__translation_test__"
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
@pytest.mark.parametrize("width", [1280, 360])
def test_translation_settings_isolated_browser(translation_fixture, tmp_path, width):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", DRIVER, CHROME, str(port), str(tmp_path / "chrome"), translation_fixture, str(width)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
