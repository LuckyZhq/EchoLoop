"""Exercise the React speech settings against an isolated in-memory API."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
NODE = shutil.which("node")
CHROME = next(
    (path for path in (
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
        str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
    ) if path and Path(path).is_file()),
    None,
)

SERVER = r"""
import http from "node:http";
import path from "node:path";
import { createServer } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";

const state = {
  asr: {
    engine: "local", model: "auto", provider: "openai", cloudModel: "whisper-1",
    providers: [
      { id: "openai", name: "OpenAI", model: "whisper-1", baseUrl: "https://api.openai.com/v1", hasKey: false },
      { id: "groq", name: "Groq", model: "whisper-large-v3-turbo", baseUrl: "https://api.groq.com/openai/v1", hasKey: true },
      { id: "custom", name: "自定义 OpenAI 兼容接口", model: "whisper-1", baseUrl: "", hasKey: false },
    ],
    local: {
      sizes: { base: {downloaded: false, mb: 145}, small: {downloaded: true, mb: 485},
               medium: {downloaded: false, mb: 1530}, large: {downloaded: false, mb: 1620} },
      target: "small", using: "small", override: "", engine: "faster-whisper", gpu: false,
      download: {status: "idle", size: null},
    },
  },
  tts: {status: "missing", percent: 0, error: ""},
  requests: [],
  fail: "",
};
let asrPolls = 0, ttsPolls = 0;
const entry = `
  import React from "react";
  import { createRoot } from "react-dom/client";
  import { SpeechSettings } from "/src/features/settings/SpeechSettings.tsx";
  import "/src/styles/looseleaf.css";
  import "/src/styles/echoloop.css";
  createRoot(document.getElementById("root")).render(
    React.createElement("main", {style: {maxWidth: "960px", margin: "24px auto", padding: "0 16px"}},
      React.createElement(SpeechSettings)));
`;
const server = http.createServer();
const vite = await createServer({
  configFile: false, root: process.cwd(), cacheDir: process.argv[1],
  plugins: [{name: "speech-test-entry", resolveId: id => id === "virtual:speech-test" ? "\0virtual:speech-test" : null,
    load: id => id === "\0virtual:speech-test" ? entry : null}, react(), tailwind()],
  resolve: {alias: {"@": path.resolve("src")}},
  define: {"import.meta.env.VITE_ECHOLOOP_BACKEND": "window.location.origin"},
  server: {middlewareMode: true, hmr: {server}}, appType: "custom",
});
const html = `<!doctype html><html lang="zh"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body><div id="root"></div><script>
  window.testPlayback = [];
  window.Audio = class {
    constructor(src) { this.src = src; }
    pause() {}
    play() {
      window.testPlayback.push({engine: "neural", src: this.src});
      return window.rejectAudio ? Promise.reject(Error("mock audio error")) : Promise.resolve();
    }
  };
  Object.defineProperty(window, "speechSynthesis", {value: {
    getVoices: () => [{name: "Test Natural", lang: "en-US"}],
    addEventListener() {}, removeEventListener() {}, cancel() {},
    speak: utterance => window.testPlayback.push({engine: "system", lang: utterance.lang})
  }});
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
</script><script type="module" src="/@id/virtual:speech-test"></script></body></html>`;
server.on("request", async (req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  const json = (data, code = 200) => {
    res.writeHead(code, {"Content-Type": "application/json"});
    res.end(JSON.stringify(data));
  };
  if (url.pathname === "/") {
    res.writeHead(200, {"Content-Type": "text/html; charset=utf-8"});
    res.end(await vite.transformIndexHtml("/", html));
    return;
  }
  if (url.pathname === "/favicon.ico") { res.writeHead(204); res.end(); return; }
  if (url.pathname === "/__test__/state") return json(state);
  if (url.pathname === "/__test__/set" && req.method === "POST") {
    let raw = "";
    for await (const chunk of req) raw += chunk;
    Object.assign(state, JSON.parse(raw));
    return json({ok: true});
  }
  if (url.pathname.startsWith("/api/")) {
    let raw = "";
    for await (const chunk of req) raw += chunk;
    const body = raw ? JSON.parse(raw) : {};
    state.requests.push({method: req.method, path: url.pathname, body});
    if (state.fail === url.pathname) {
      state.fail = "";
      return json({error: "模拟服务出错"}, 400);
    }
    if (url.pathname === "/api/asr" && req.method === "GET") {
      if (state.delayAsr) {
        const stale = JSON.parse(JSON.stringify(state.asr));
        const delay = state.delayAsr;
        state.delayAsr = 0;
        await new Promise(resolve => setTimeout(resolve, delay));
        return json(stale);
      }
      if (state.asr.local.download.status === "downloading" && ++asrPolls >= 2) {
        state.asr.local.sizes[state.asr.local.download.size].downloaded = true;
        state.asr.local.download = {status: "done", size: state.asr.local.download.size, percent: 100};
      }
      return json(state.asr);
    }
    if (url.pathname === "/api/asr" && req.method === "POST") {
      if (state.delayPost) {
        const delay = state.delayPost;
        state.delayPost = 0;
        await new Promise(resolve => setTimeout(resolve, delay));
      }
      if (body.engine === "cloud" && body.provider === "custom") return json({error: "先在「服务商与密钥」里填写自定义 API 的地址。"}, 400);
      Object.assign(state.asr, body);
      if (body.model) state.asr.local.target = body.model === "auto" ? "small" : body.model;
      return json(state.asr);
    }
    if (url.pathname === "/api/asr/download" && req.method === "POST") {
      asrPolls = 0;
      state.asr.local.download = {status: "downloading", size: body.size, percent: 46};
      return json(state.asr);
    }
    if (url.pathname === "/api/tts/status" && req.method === "GET") {
      if (state.tts.status === "downloading" && ++ttsPolls >= 2) state.tts = {status: "ready", percent: 100, error: ""};
      return json(state.tts);
    }
    if (url.pathname === "/api/tts/download" && req.method === "POST") {
      ttsPolls = 0;
      state.tts = {status: "downloading", percent: 37, error: ""};
      return json(state.tts);
    }
    return json({error: "unexpected test API request"}, 404);
  }
  vite.middlewares(req, res, () => {res.writeHead(404); res.end();});
});
server.listen(0, "127.0.0.1", () => console.log("READY " + server.address().port));
"""

DRIVER = r"""
const {spawn} = require("node:child_process");
const [chrome, profile, url] = process.argv.slice(1);
const browser = spawn(chrome, ["--headless=new", "--disable-gpu", "--remote-debugging-port=0",
  `--user-data-dir=${profile}`, "about:blank"], {stdio: "ignore"});
const fs = require("node:fs");
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
(async () => {
  let port;
  for (let tries = 0; tries < 100; tries++) {
    try { port = fs.readFileSync(`${profile}/DevToolsActivePort`, "utf8").split("\n")[0]; break; } catch { await pause(100); }
  }
  if (!port) throw Error("Chrome did not start");
  const [tab] = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  const socket = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise(resolve => socket.addEventListener("open", resolve, {once: true}));
  let sequence = 0;
  const pending = new Map();
  socket.addEventListener("message", event => {
    const message = JSON.parse(event.data);
    if (!message.id || !pending.has(message.id)) return;
    const {resolve, reject} = pending.get(message.id);
    pending.delete(message.id);
    message.error ? reject(Error(message.error.message)) : resolve(message.result);
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, {resolve, reject});
    socket.send(JSON.stringify({id, method, params}));
  });
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Page.navigate", {url});
  await pause(1500);
  const result = await send("Runtime.evaluate", {awaitPromise: true, returnByValue: true, expression: `(${async function () {
    const wait = async (check, label) => {
      for (let tries = 0; tries < 100; tries++) {
        if (check()) return;
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      throw Error("Timed out: " + label);
    };
    const text = value => document.body.innerText.includes(value);
    const select = (selector, value) => {
      const element = document.querySelector(selector);
      element.value = value;
      element.dispatchEvent(new Event("change", {bubbles: true}));
    };
    const click = value => {
      const button = [...document.querySelectorAll("button")].find(item => item.textContent.includes(value));
      if (!button) throw Error("Missing button: " + value);
      button.click();
    };
    const state = () => fetch("/__test__/state").then(response => response.json());
    const set = values => fetch("/__test__/set", {method: "POST", body: JSON.stringify(values)});
    const assert = (condition, message) => { if (!condition) throw Error(message); };

    await wait(() => document.querySelector("#asr-engine"), "initial settings");
    assert(text("CPU（faster-whisper）"), "automatic device status missing");
    select("#asr-engine", "cloud");
    await wait(() => text("先在「服务商与密钥」里填写"), "cloud key warning");
    assert(!(await state()).requests.some(item => item.method === "POST" && item.path === "/api/asr"), "missing key saved cloud automatically");
    select("#asr-provider", "groq");
    assert(document.querySelector("#asr-cloud-model").value === "whisper-large-v3-turbo", "provider model did not change");
    click("保存云端识别设置");
    await wait(() => text("已保存"), "cloud save");
    let log = (await state()).requests;
    assert(log.some(item => item.path === "/api/asr" && item.body.engine === "cloud" &&
      item.body.provider === "groq" && item.body.cloudModel === "whisper-large-v3-turbo"), "incorrect cloud request");
    select("#asr-provider", "custom");
    click("保存云端识别设置");
    await wait(() => text("先在「服务商与密钥」里填写自定义 API 的地址"), "cloud validation error");
    select("#asr-engine", "local");
    await wait(() => text("已保存") && !document.querySelector("#asr-provider"), "local save");
    select("#asr-engine", "cloud");
    await wait(() => document.querySelector("#asr-provider")?.value === "groq" && text("已保存"), "restore saved cloud provider");
    assert(document.querySelector("#asr-cloud-model").value === "whisper-large-v3-turbo", "stale cloud model remained after switching engines");
    select("#asr-engine", "local");
    await wait(() => text("已保存") && !document.querySelector("#asr-provider"), "return to local");
    select("#asr-model", "large");
    await wait(() => text("下载大模型"), "model selection");
    click("下载大模型");
    await wait(() => text("正在后台下载大模型") && text("46%"), "ASR progress");
    await wait(() => text("大 · 1.6 GB · 已下载"), "ASR completion");
    log = (await state()).requests;
    assert(log.some(item => item.path === "/api/asr/download" && item.body.size === "large"), "incorrect ASR download request");

    click("下载神经语音");
    await wait(() => text("正在下载神经语音模型") && text("37%"), "TTS progress");
    await wait(() => text("神经语音已就绪"), "TTS completion");
    click("试听");
    assert(window.testPlayback.at(-1)?.engine === "neural", "neural preview not played");
    assert(window.testPlayback.at(-1).src.includes("/api/tts?") && window.testPlayback.at(-1).src.includes("accent=us"), "incorrect neural preview URL");
    window.rejectAudio = true;
    click("试听");
    await wait(() => window.testPlayback.at(-1)?.engine === "system", "neural playback fallback");
    select("#tts-voice", "au");
    click("试听");
    assert(window.testPlayback.at(-1)?.engine === "system", "unsupported neural accent did not use system voice");
    assert(localStorage.getItem("voice") === "au", "voice preference not saved");
    select("#tts-engine", "system");
    assert(localStorage.getItem("ttsEngine") === "system", "TTS preference not saved");

    await set({fail: "/api/asr"});
    select("#asr-model", "base");
    await wait(() => text("模拟服务出错"), "server error");
    assert(document.querySelector("#asr-model").value === "large", "failed model update changed selection");

    await set({tts: {status: "error", percent: 14, error: "模拟下载失败"}, fail: "/api/tts/download"});
    select("#tts-engine", "neural");
    window.dispatchEvent(new Event("pageshow"));
    await wait(() => text("下载失败：模拟下载失败"), "TTS download error");
    await wait(() => !text("模拟服务出错"), "ASR status refresh");
    click("下载神经语音");
    await wait(() => [...document.querySelectorAll('[role="alert"]')].some(item => item.textContent.includes("模拟服务出错")), "TTS request error");
    click("下载神经语音");
    await wait(() => text("神经语音已就绪"), "TTS retry");

    await set({delayPost: 250, delayAsr: 700});
    select("#asr-model", "medium");
    for (let tries = 0; tries < 50; tries++) {
      if ((await state()).requests.some(item => item.path === "/api/asr" && item.body.model === "medium")) break;
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    window.dispatchEvent(new Event("pageshow"));
    await wait(() => document.querySelector("#asr-model").value === "medium", "delayed model save");
    await new Promise(resolve => setTimeout(resolve, 900));
    assert(document.querySelector("#asr-model").value === "medium", "stale status overwrote the saved model");
    return "speech settings interactions passed";
  }})()`});
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || "browser evaluation failed");
  console.log(result.result.value);
  socket.close();
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => browser.kill());
"""


def start_server(cache_dir):
    process = subprocess.Popen(
        [NODE, "--input-type=module", "-e", SERVER, str(cache_dir)],
        cwd=FRONTEND, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    line = process.stdout.readline().strip()
    if not line.startswith("READY "):
        process.terminate()
        raise RuntimeError(f"Mock server failed: {line} {process.stderr.read()}")
    return process, f"http://127.0.0.1:{line.split()[1]}"


@pytest.mark.skipif(not NODE or not CHROME or not (FRONTEND / "node_modules").is_dir(), reason="Node, Chrome/Edge, and frontend dependencies are required")
def test_speech_settings_with_mocked_api(tmp_path):
    process, url = start_server(tmp_path / "vite-cache")
    try:
        result = subprocess.run(
            [NODE, "-e", DRIVER, str(CHROME), str(tmp_path / "chrome-profile"), url],
            cwd=FRONTEND, capture_output=True, text=True, timeout=45,
        )
        assert result.returncode == 0, result.stderr
        assert "speech settings interactions passed" in result.stdout
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="echoloop-speech-") as directory:
        process, url = start_server(Path(directory) / "vite-cache")
        print(url, flush=True)
        try:
            process.wait()
        except KeyboardInterrupt:
            process.terminate()
