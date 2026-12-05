import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from test_knowledge_frontend import CHROME


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
NODE = shutil.which("node")
NPM = shutil.which("npm")


def playwright_path():
    if not NODE or not NPM:
        return None
    result = subprocess.run([NPM, "root", "-g"], capture_output=True, text=True, timeout=15)
    if result.returncode:
        return None
    modules = Path(result.stdout.strip())
    return next((path for path in (
        modules / "playwright",
        modules / "@playwright" / "cli" / "node_modules" / "playwright",
    ) if (path / "package.json").is_file()), None)


VITE_FIXTURE = r"""
import { build, createServer } from VITE;
import react from REACT;
import tailwind from TAILWIND;

const app = `
  import React from "react";
  import { createRoot } from "react-dom/client";
  import { DataSettings } from "/src/features/settings/DataSettings.tsx";
  import "/src/styles/looseleaf.css";
  import "/src/styles/echoloop.css";
  createRoot(document.getElementById("root")).render(React.createElement(DataSettings));
`;
const fixture = {
  name: "isolated-data-settings-fixture",
  resolveId(id) { if (id === "virtual:data-fixture") return "\0virtual:data-fixture"; },
  load(id) { if (id === "\0virtual:data-fixture") return app; },
  configureServer(server) {
    server.middlewares.use((request, response, next) => {
      if (request.url !== "/fixture") return next();
      response.setHeader("Content-Type", "text/html");
      response.end('<!doctype html><html lang="zh"><meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div><script type="module" src="/@id/virtual:data-fixture"></script></html>');
    });
  },
};
const config = {
  root: FRONTEND,
  configFile: false,
  cacheDir: CACHE,
  plugins: [fixture, react(), tailwind()],
  resolve: { alias: { "@": SRC } },
  server: { host: "127.0.0.1", port: PORT, strictPort: true, hmr: false },
};
if (process.env.TEST_BUILD_DIR) {
  await build({ ...config, build: { outDir: process.env.TEST_BUILD_DIR, emptyOutDir: false, rollupOptions: { input: "virtual:data-fixture" } } });
} else {
  const server = await createServer(config);
  await server.listen();
}
"""


BROWSER_TEST = r"""
const assert = require("node:assert/strict");
const { chromium } = require(process.env.TEST_PLAYWRIGHT);

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.TEST_CHROME, headless: true });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 900 },
    serviceWorkers: "block",
    acceptDownloads: true,
  });
  const page = await context.newPage();
  let accept = false;
  let blocked = false;
  let created = false;
  let jobPolls = 0;
  let failJob = false;
  let failNetwork = false;
  let failBackupSettings = false;
  let failRestore = false;
  let restartPollsToFail = 0;
  let restartNeverReturns = false;
  let running = false;
  let currentLan = false;
  const calls = [];
  const dialogs = [];
  const backup = {
    folder: "", keep: 10, last: 0, lastError: "", files: [],
    suggestions: [{ label: "测试文件夹", path: "C:\\missing" }],
  };
  const network = () => ({
    lan: currentLan, running, needsRestart: currentLan !== running,
    ip: "192.0.2.1", url: running ? "http://192.0.2.1:8765/?key=fake" : null, others: [],
  });
  const storage = {
    libraryBytes: 4096, articleBytes: 1024, videoBytes: 4096,
    videos: [{ id: "video-1", title: "测试视频", bytes: 4096, height: 1080, audioOnly: false }],
  };
  page.on("dialog", async dialog => {
    dialogs.push(dialog.message());
    if (accept) await dialog.accept(); else await dialog.dismiss();
  });
  await context.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== process.env.TEST_ORIGIN) return route.abort();
    if (!url.pathname.startsWith("/api/")) return route.continue();
    calls.push({ method: request.method(), path: url.pathname + url.search, body: request.postData() });
    if (blocked && (url.pathname === "/api/backup" || url.pathname === "/api/network")) {
      return route.fulfill({ status: 403, json: { error: "只能在本机操作" } });
    }
    if (url.pathname === "/api/storage") return route.fulfill({ json: storage });
    if (url.pathname === "/api/backup") return route.fulfill({ json: backup });
    if (url.pathname === "/api/backup/export") return route.fulfill({
      status: 200, contentType: "application/zip", headers: { "Content-Disposition": 'attachment; filename="fixture.zip"' }, body: "fixture",
    });
    if (url.pathname === "/api/backup/settings") {
      if (failBackupSettings) return route.fulfill({ status: 403, json: { error: "不能保存此目录" } });
      const data = JSON.parse(request.postData());
      if (data.folder && !created) return route.fulfill({ status: 404, json: { error: "文件夹不存在" } });
      Object.assign(backup, data);
      return route.fulfill({ json: backup });
    }
    if (url.pathname === "/api/backup/mkdir") {
      created = true;
      return route.fulfill({ json: { ok: true } });
    }
    if (url.pathname === "/api/backup/now") {
      backup.last = 1700000000;
      backup.files = ["fixture.zip"];
      return route.fulfill({ json: backup });
    }
    if (url.pathname === "/api/backup/import") return failRestore
      ? route.fulfill({ status: 400, json: { error: "无效的备份文件" } })
      : route.fulfill({ json: { restored: 2, keptAside: 1, asideFolder: "data/backups/fixture" } });
    if (url.pathname === "/api/network" && request.method() === "POST") {
      if (failNetwork) return route.fulfill({ status: 403, json: { error: "没有修改权限" } });
      const data = JSON.parse(request.postData());
      currentLan = data.lan;
      return route.fulfill({ json: network() });
    }
    if (url.pathname === "/api/network") {
      if (restartNeverReturns || restartPollsToFail > 0) {
        restartPollsToFail -= 1;
        return route.abort("connectionreset");
      }
      return route.fulfill({ json: network() });
    }
    if (url.pathname === "/api/network/qr.svg") return route.fulfill({
      contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
    });
    if (url.pathname === "/api/restart") {
      running = currentLan;
      restartPollsToFail = 2;
      return route.abort("connectionreset");
    }
    if (url.pathname === "/api/video/video-1/shrink") return route.fulfill({ json: { id: "job-1" } });
    if (url.pathname === "/api/jobs/job-1") {
      if (failJob) return route.fulfill({ status: 503, json: { error: "状态暂不可用" } });
      jobPolls += 1;
      return route.fulfill({ json: jobPolls < 2
        ? { id: "job-1", stage: "working", percent: 40 }
        : { id: "job-1", stage: "done", percent: 100, result: { before: 4096, after: 2048 } } });
    }
    return route.fulfill({ status: 500, json: { error: "unexpected mock request" } });
  });
  const count = path => calls.filter(call => call.path.startsWith(path)).length;
  const text = value => page.getByText(value, { exact: false }).first();
  try {
    await page.goto(process.env.TEST_ORIGIN + "/fixture");
    await text("测试视频").waitFor();
    await text("还没有自动备份过").waitFor();
    await page.screenshot({ path: process.env.TEST_DESKTOP, fullPage: true });

    const shrink = page.getByRole("button", { name: "测试视频：压缩到 480p" });
    await shrink.click();
    assert.equal(count("/api/video/video-1/shrink"), 0);
    assert.match(dialogs.at(-1), /不能撤销/);
    accept = true;
    await shrink.click();
    await text("已压缩：").waitFor();
    assert.equal(count("/api/video/video-1/shrink"), 1);
    assert.ok(jobPolls >= 2);

    await page.getByLabel("导出时包含视频").check();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("link", { name: "下载备份" }).click(),
    ]);
    assert.equal(download.suggestedFilename(), "fixture.zip");
    assert.equal(count("/api/backup/export?videos=1"), 1);

    await page.getByRole("button", { name: "测试文件夹" }).click();
    accept = false;
    await page.getByRole("button", { name: "保存备份设置" }).click();
    await text("文件夹不存在").waitFor();
    assert.equal(count("/api/backup/mkdir"), 0);
    accept = true;
    await page.getByRole("button", { name: "保存备份设置" }).click();
    await text("运行期间每天自动备份一次").waitFor();
    assert.equal(count("/api/backup/mkdir"), 1);
    assert.match(dialogs.at(-1), /新建/);
    await page.getByRole("button", { name: "立即备份" }).click();
    await text("备份完成").waitFor();
    failBackupSettings = true;
    await page.getByLabel("备份文件夹").fill("C:\\denied");
    await page.getByRole("button", { name: "保存备份设置" }).click();
    await text("不能保存此目录").waitFor();
    assert.equal(count("/api/backup/mkdir"), 1);
    failBackupSettings = false;

    const file = { name: "fixture.zip", mimeType: "application/zip", buffer: Buffer.from("mock") };
    accept = false;
    await page.getByLabel("从备份恢复").setInputFiles(file);
    assert.equal(count("/api/backup/import"), 0);
    assert.match(dialogs.at(-1), /替换.*另存/s);
    accept = true;
    await page.getByLabel("从备份恢复").setInputFiles(file);
    await text("已恢复 2 个文件").waitFor();
    assert.equal(count("/api/backup/import"), 1);
    failRestore = true;
    await page.getByLabel("从备份恢复").setInputFiles(file);
    await text("无效的备份文件").waitFor();
    failRestore = false;

    failNetwork = true;
    await page.getByRole("switch", { name: "允许手机访问" }).click();
    await text("没有修改权限").waitFor();
    assert.equal(await page.getByRole("switch", { name: "允许手机访问" }).isChecked(), false);
    failNetwork = false;
    await page.getByRole("switch", { name: "允许手机访问" }).check();
    await text("更改将在重启后生效").waitFor();
    accept = false;
    await page.getByRole("button", { name: "立即重启" }).click();
    assert.equal(count("/api/restart"), 0);
    accept = true;
    await page.getByRole("button", { name: "立即重启" }).click();
    await text("重启完成").waitFor();
    await page.getByAltText("手机访问二维码").waitFor();
    assert.equal(count("/api/restart"), 1);
    assert.ok(calls.filter(call => call.path === "/api/network" && call.method === "GET").length >= 4);
    accept = false;
    await page.getByRole("button", { name: "更换访问密钥" }).click();
    assert.equal(calls.filter(call => call.path === "/api/network" && call.body?.includes("newKey")).length, 0);
    accept = true;
    await page.getByRole("button", { name: "更换访问密钥" }).click();
    await page.waitForFunction(() => document.querySelector('img[alt="手机访问二维码"]')?.getAttribute("src")?.endsWith("v=1"));
    assert.equal(calls.filter(call => call.path === "/api/network" && call.body?.includes("newKey")).length, 1);

    await page.setViewportSize({ width: 375, height: 812 });
    await page.getByRole("button", { name: "测试视频：压缩到 480p" }).focus();
    await page.keyboard.press("Tab");
    assert.notEqual(await page.evaluate(() => document.activeElement?.tagName), "BODY");
    await page.screenshot({ path: process.env.TEST_MOBILE, fullPage: true });
    const overflow = await page.evaluate(() => ({
      width: window.innerWidth,
      scrollWidth: document.documentElement.scrollWidth,
      elements: [...document.querySelectorAll("*")]
        .filter(element => element.scrollWidth > element.clientWidth || element.getBoundingClientRect().right > window.innerWidth)
        .map(element => ({ tag: element.tagName, className: element.className, right: element.getBoundingClientRect().right, scrollWidth: element.scrollWidth, clientWidth: element.clientWidth })),
    }));
    assert.ok(overflow.scrollWidth <= overflow.width, JSON.stringify(overflow));

    failJob = true;
    await shrink.click();
    await text("无法确认压缩状态").waitFor();
    assert.equal(await shrink.isDisabled(), true);
    assert.equal(count("/api/video/video-1/shrink"), 2);

    await page.getByRole("switch", { name: "允许手机访问" }).uncheck();
    await text("更改将在重启后生效").waitFor();
    restartNeverReturns = true;
    await page.getByRole("button", { name: "立即重启" }).click();
    await text("重启后 20 秒内未能确认服务状态").waitFor({ timeout: 25000 });
    assert.equal(count("/api/restart"), 2);

    blocked = true;
    const restricted = await context.newPage();
    await restricted.goto(process.env.TEST_ORIGIN + "/fixture");
    await restricted.getByText("备份设置不可用。").waitFor();
    await restricted.getByText("手机访问设置不可用。").waitFor();
    assert.equal(await restricted.getByRole("link", { name: "下载备份" }).count(), 0);
    assert.equal(await restricted.getByRole("switch", { name: "允许手机访问" }).count(), 0);
    await restricted.close();
    console.log("isolated data settings interactions passed");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


@pytest.mark.skipif(not NODE or not NPM or not CHROME, reason="Node, npm and Chrome/Edge are required")
def test_data_settings_in_isolated_browser(tmp_path):
    playwright = playwright_path()
    if not playwright:
        pytest.skip("Playwright is not installed")
    if not (FRONTEND / "node_modules" / "vite").is_dir():
        pytest.skip("frontend dependencies are not installed")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    fixture = VITE_FIXTURE
    for key, value in {
        "VITE": (FRONTEND / "node_modules/vite/dist/node/index.js").as_uri(),
        "REACT": (FRONTEND / "node_modules/@vitejs/plugin-react/dist/index.js").as_uri(),
        "TAILWIND": (FRONTEND / "node_modules/@tailwindcss/vite/dist/index.mjs").as_uri(),
        "FRONTEND": str(FRONTEND),
        "CACHE": str(tmp_path / "vite-cache"),
        "SRC": str(FRONTEND / "src"),
        "PORT": port,
    }.items():
        fixture = fixture.replace(key, json.dumps(value))
    server_script = tmp_path / "server.mjs"
    server_script.write_text(fixture, encoding="utf-8")
    driver_script = tmp_path / "browser.cjs"
    driver_script.write_text(BROWSER_TEST, encoding="utf-8")
    log = tmp_path / "server.log"
    env = os.environ.copy()
    env.update({
        "TEST_PLAYWRIGHT": str(playwright),
        "TEST_CHROME": str(CHROME),
        "TEST_ORIGIN": origin,
        "TEST_DESKTOP": str(tmp_path / "desktop.png"),
        "TEST_MOBILE": str(tmp_path / "mobile.png"),
    })
    build_env = {**env, "TEST_BUILD_DIR": str(tmp_path / "build")}
    built = subprocess.run([NODE, str(server_script)], cwd=FRONTEND, env=build_env, capture_output=True, text=True, timeout=60)
    assert built.returncode == 0, built.stdout + built.stderr
    assert list((tmp_path / "build").rglob("*.js"))
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen([NODE, str(server_script)], cwd=FRONTEND, stdout=output, stderr=output)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    pytest.fail(f"Vite fixture stopped: {log.read_text(encoding='utf-8')}")
                try:
                    with urllib.request.urlopen(f"{origin}/fixture", timeout=0.5):
                        break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.2)
            else:
                pytest.fail(f"Vite fixture did not start: {log.read_text(encoding='utf-8')}")
            result = subprocess.run([NODE, str(driver_script)], env=env, capture_output=True, text=True, timeout=90)
            assert result.returncode == 0, result.stdout + result.stderr
            print(f"Browser screenshots: {tmp_path}")
        finally:
            server.terminate()
            server.wait(timeout=10)
