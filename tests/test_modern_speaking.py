"""Production React speaking flows with native Chromium recording and isolated storage."""
import json
import os
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from echoloop import asr, config, i18n, placement, reading, server, settings, speaking, translate, words
from test_knowledge_frontend import CHROME, STATIC
from test_modern_data_settings import NODE, playwright_path

FFMPEG = shutil.which("ffmpeg")
REFERENCE = "The students organised their presentation before the seminar."
TRANSCRIPT = REFERENCE.replace("organised", "organized")
OLD_REC = "0123456789abcdef.wav"


@pytest.fixture(scope="session")
def speaking_media(tmp_path_factory):
    if not FFMPEG:
        pytest.skip("FFmpeg is required for the isolated microphone/clip fixture")
    directory = tmp_path_factory.mktemp("speaking-media")
    wav = directory / "tone.wav"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:sample_rate=44100", "-t", "6", "-ac", "1",
                    "-c:a", "pcm_s16le", str(wav)], timeout=20, check=True)
    return wav


@pytest.fixture
def live_speaking(tmp_path, monkeypatch, speaking_media):
    library = tmp_path / "library"
    library.mkdir()
    for module in [config, i18n, placement, server, speaking]:
        monkeypatch.setattr(module, "LIBRARY_DIR", library)
    for name, path in [
        ("SPEAKING_DIR", library / "speaking"), ("REC_DIR", library / "speaking" / "rec"),
        ("HISTORY_PATH", library / "speaking" / "history.json"),
    ]:
        monkeypatch.setattr(speaking, name, path)
    monkeypatch.setattr(settings, "SETTINGS_PATH", library / "settings.json")
    monkeypatch.setattr(i18n, "SETTINGS_PATH", library / "language.json")
    monkeypatch.setattr(placement, "PROFILE_PATH", library / "profile.json")
    monkeypatch.setattr(asr, "ASR_PATH", library / "asr.json")
    monkeypatch.setattr(reading, "ARTICLES_DIR", library / "articles")
    i18n.save({"ui": "zh-CN", "native": "zh-CN"})
    server.save_json(settings.SETTINGS_PATH, {"engine": "api", "base_url": "http://127.0.0.1:9", "model": "fixture"})
    server.save_json(asr.ASR_PATH, {"engine": "local", "model": "small"})
    monkeypatch.setattr(asr, "is_downloaded", lambda _size: False)
    monkeypatch.setattr(asr, "_gpu", lambda: False)
    monkeypatch.setattr(asr, "_start_upgrade", lambda _settings: None)

    video = library / "clip"
    video.mkdir()
    shutil.copyfile(speaking_media, video / "video.wav")
    server.save_json(video / "data.json", {
        "id": "clip", "video": "video.wav", "title": "Fixture video",
        "cues": [{"text": REFERENCE, "zh": "学生们组织了报告。", "start": 1, "end": 3.5}],
    })
    reading.save_article({"id": "a0123456789ab", "title": "Fixture periodical", "section": "periodical",
                          "cues": [{"i": 0, "text": REFERENCE},
                                   {"i": 1, "text": "Practicing English every day builds confidence and fluency."}]})

    for word in ["prepare", "reflect"]:
        words.add({"en": word, "zh": "示例词", "type": "word"}, "article")
    words.add_sentence({"text": "Practice makes perfect.", "zh": "熟能生巧。"})
    speaking.REC_DIR.mkdir(parents=True)
    shutil.copyfile(speaking_media, speaking.REC_DIR / OLD_REC)
    speaking.add_history({"kind": "test", "part": 1, "question": "Legacy practice question?",
                          "transcript": "I practise English twice a week.", "rec": OLD_REC,
                          "result": {"overall": 6.5, "sample": "This is a legacy sample."}})

    observed = {"recognize": [], "messages": []}

    def fake_recognition(path):
        data = path.read_bytes()
        assert data.startswith(b"\x1aE\xdf\xa3"), "expected an actual Chromium WebM recording"
        observed["recognize"].append(path)
        text = "I prepared a useful presentation for college." if observed.get("scenario") == "exam" else TRANSCRIPT
        return {"text": text, "words": [{"word": word, "start": index * .26, "end": index * .26 + .18}
                                        for index, word in enumerate(text.split())],
                "duration": 3.3, "engine": "local"}

    def fake_chat(source, _settings, instructions, **_options):
        observed["messages"].append((json.loads(source), instructions))
        if len(observed["messages"]) == 1:
            raise RuntimeError("fixture feedback failure")
        return json.dumps({"overall": 13 if "CET-SET6" in instructions else 6.5,
                           "criteria": [{"name": "流利度", "band": 7, "comment": "语句连贯"}],
                           "strengths": ["表达清楚"], "improve": ["增加例子"],
                           "corrections": [{"original": "a useful", "better": "a practical", "why": "更贴切"}],
                           "vocabulary": [{"instead": "useful", "try": "practical", "why": "具体"}],
                           "sample": "This is a reference answer."})

    monkeypatch.setattr(asr, "recognize", fake_recognition)
    monkeypatch.setattr(translate, "chat", fake_chat)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", library, observed
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


@pytest.mark.parametrize("scenario", ["shadow", "exam", "lifecycle", "background"])
def test_modern_speaking(live_speaking, speaking_media, tmp_path, scenario):
    playwright = playwright_path()
    if not CHROME or not NODE or not playwright:
        pytest.skip("Chromium and Node Playwright are required")
    assert (STATIC / "modern" / "index.html").is_file(), "Build the production frontend before the browser tests"
    base, library, observed = live_speaking
    observed["scenario"] = scenario
    script = tmp_path / "speaking.cjs"
    script.write_text(BROWSER, encoding="utf-8")
    result = subprocess.run([NODE, str(script), base, scenario, str(speaking_media)],
                            encoding="utf-8", errors="replace", capture_output=True, timeout=95,
                            env={**os.environ, "TEST_CHROME": CHROME, "TEST_PLAYWRIGHT": str(playwright)})
    assert result.returncode == 0, result.stderr + result.stdout
    assert observed["recognize"], "the Python endpoint received native microphone recordings"
    history = json.loads((library / "speaking" / "history.json").read_text(encoding="utf-8"))
    shadows = [entry for entry in history if entry["kind"] == "shadow"]
    if scenario == "shadow":
        assert len(shadows) == 2
        assert all(entry["score"] == 1.0 and entry["text"] == REFERENCE for entry in shadows)
        assert {entry["source"] for entry in shadows} == {"video", "passage"}
    if scenario == "exam":
        model_inputs = [source for source, _instructions in observed["messages"]]
        assert len(model_inputs) == 3
        assert all(set(source) == {"part", "question", "transcript", "delivery"} for source in model_inputs)
        assert {item["part"] for item in model_inputs} == {1, 2}
        assert words.find(words.load(), "prepare")["srs"]["reps"] == 1
        assert (library / "speaking" / "rec" / OLD_REC).exists()
    if scenario == "background":
        assert len(shadows) == 2
        assert all(entry["score"] == 1.0 and entry["text"] == REFERENCE for entry in shadows)

BROWSER = r'''
const assert = require("node:assert/strict");
const { chromium } = require(process.env.TEST_PLAYWRIGHT);
const [base, scenario, wav] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.TEST_CHROME, headless: true,
    args: ["--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream", "--use-file-for-fake-audio-capture=" + wav],
  });
  try {
    const context = await browser.newContext({ permissions: ["microphone"], viewport: { width: 1320, height: 900 } });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const unexpected = [];
    page.on("pageerror", error => unexpected.push(error.message));
    const posts = [];
    page.on("request", request => { if (request.method() === "POST") posts.push(new URL(request.url()).pathname); });
    await page.addInitScript(() => {
      const mic = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      const NativeContext = window.AudioContext;
      const NativeAudio = window.Audio;
      const mediaURL = URL.createObjectURL;
      const revoke = URL.revokeObjectURL;
      const realTimeout = window.setTimeout.bind(window);
      const mono = performance.now.bind(performance);
      localStorage.setItem("ttsEngine", "neural");
      window.spy = { calls: 0, tracks: [], contexts: [], audio: [], made: [], released: [], limits: [],
        accelerate: false, timeJump: 0 };
      performance.now = () => mono() + window.spy.timeJump;
      navigator.mediaDevices.getUserMedia = async options => {
        window.spy.calls++;
        window.spy.constraints = options;
        if (window.spy.denied) throw new DOMException("Denied", "NotAllowedError");
        const stream = await mic(options);
        window.spy.tracks.push(...stream.getTracks());
        if (window.spy.hold) await new Promise(resolve => { window.releaseMicrophone = resolve; });
        return stream;
      };
      window.AudioContext = class extends NativeContext {
        constructor() { super(); window.spy.contexts.push(this); }
      };
      window.Audio = function(...args) {
        const element = new NativeAudio(...args);
        window.spy.audio.push(element);
        return element;
      };
      window.Audio.prototype = NativeAudio.prototype;
      URL.createObjectURL = blob => { const url = mediaURL(blob); window.spy.made.push(url); return url; };
      URL.revokeObjectURL = url => { window.spy.released.push(url); revoke(url); };
      window.setTimeout = (fn, ms, ...args) => {
        if ([30000, 45000, 90000, 120000].includes(ms)) {
          window.spy.limits.push(ms);
          return realTimeout(fn, window.spy.accelerate ? 1050 : ms, ...args);
        }
        return realTimeout(fn, ms, ...args);
      };
    });
    await page.route("**/api/tts/status", route => route.fulfill({ json: { status: "ready" } }));
    await page.route("**/api/tts?*", route => route.fulfill({ path: wav, contentType: "audio/wav" }));
    const go = async () => page.goto(base + "/modern/#/speaking");
    const button = (name, parent = page) => parent.getByRole("button", { name, exact: typeof name === "string" });
    const wait = (fn, arg) => page.waitForFunction(fn, arg, { timeout: 8000 });
    const micOff = () => wait(() => window.spy.tracks.every(t => t.readyState === "ended")
      && window.spy.contexts.every(ctx => ctx.state === "closed"));
    const draft = page.getByRole("textbox", { name: "准备笔记" });
    const active = () => page.getByRole("status").filter({ hasText: /^录音中$/u }).waitFor();
    const waitData = () => page.waitForTimeout(650);
    const readAPI = async path => (await page.request.get(base + path)).json();
    const openRecording = async label => { await button(label).click(); await active(); await waitData(); };
    const stop = async () => { await button("停止录音").click(); };
    const switchTab = async name => { await button(name).click(); };
    const setHidden = async hidden => {
      await page.evaluate(h => {
        Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (h ? "hidden" : "visible") });
        Object.defineProperty(document, "hidden", { configurable: true, get: () => h });
        document.dispatchEvent(new Event("visibilitychange"));
      }, hidden);
    };

    await go();
    await page.getByTestId("modern-speaking").waitFor();
    assert.equal(await page.getByRole("navigation", { name: "主要导航" })
      .getByRole("link", { name: "口语练习" }).getAttribute("href"), "#/speaking");

    if (scenario === "shadow") {
      const panel = page.locator("#speaking-shadow");
      const prompt = panel.locator(".speaking-prompt");
      await prompt.getByText("The students organised their presentation before the seminar.").waitFor();
      await page.getByLabel("先不看原文").check();
      assert.equal(await prompt.count(), 0);
      await button("显示原文").click();
      await prompt.waitFor();
      assert.equal(await panel.getByText("学生们组织了报告。").count(), 0);
      await page.getByLabel("先不看原文").uncheck();
      await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent("keydown", {
        key: " ", code: "Space", bubbles: true, isComposing: true,
      })));
      assert.equal(await page.evaluate(() => window.spy.calls), 0);

      await button(/听原句/u).click();
      await wait(() => window.spy.audio.some(audio => !audio.paused && audio.currentTime >= 1 && audio.currentTime < 3.5));
      await wait(() => window.spy.audio.every(audio => audio.paused && !audio.getAttribute("src")));
      await openRecording("开始跟读");
      assert.deepEqual(await page.evaluate(() => window.spy.constraints.audio), { echoCancellation: true, noiseSuppression: true });
      await stop();
      await panel.getByText("识别文本匹配").waitFor();
      await panel.getByText("100%").waitFor();
      await micOff();
      assert.ok((await page.evaluate(() => window.spy.contexts.length)) > 0);
      await button("我的录音").click();
      await wait(() => window.spy.audio.some(audio => audio.src.startsWith("blob:") && !audio.paused));
      await button("分级阅读句子").click();
      await wait(() => window.spy.made.length > 0 && window.spy.made.every(url => window.spy.released.includes(url)));
      await panel.getByText("分级阅读 · Fixture periodical").waitFor();
      if (!(await prompt.textContent()).startsWith("The students")) await button(/下一句/u).click();
      const tts = page.waitForRequest(request => new URL(request.url()).pathname === "/api/tts");
      await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "r", bubbles: true })));
      assert.equal(new URL((await tts).url()).searchParams.get("speed"), "1");
      await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: " ", code: "Space", bubbles: true, cancelable: true })));
      await active();
      assert.ok(await page.evaluate(() => window.spy.audio.every(audio => audio.paused)), "recording stops source audio");
      await waitData();
      await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: " ", code: "Space", bubbles: true, cancelable: true })));
      await panel.getByText("100%").waitFor();
      await wait(async () => (await (await fetch("/api/speaking")).json()).shadowToday === 2);
      assert.equal((await readAPI("/api/speaking")).shadowCount, 2);
      await page.evaluate(() => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })));
      await wait(() => !document.querySelector("#speaking-shadow .speaking-result"));
      for (const width of [820, 390]) {
        await page.setViewportSize({ width, height: 850 });
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      }
      await page.reload();
      await panel.getByText("分级阅读 · Fixture periodical").waitFor();
      await page.goto(base + "/speaking");
      await page.locator("#recShadow").waitFor();

    } else if (scenario === "exam") {
      await switchTab("口语模考");
      await button(/六级口语/u).waitFor();
      await page.getByText("Practice makes perfect.").waitFor();
      await page.getByLabel(/prepare/u).waitFor();
      const targetRequest = page.waitForRequest(request => new URL(request.url()).pathname === "/api/output/targets");
      await button("换一批").click();
      await targetRequest;
      await page.getByLabel(/prepare/u).waitFor();
      await button(/Part 3/u).click();
      await page.locator("#speaking-test .speaking-prompt").waitFor();
      await button(/Part 2/u).click();
      await page.getByText("Key points:").waitFor();
      await button("开始准备（1 分钟）").click();
      await page.getByText("剩余 60 秒", { exact: false }).waitFor();
      await draft.fill("practice notes");
      await draft.press("Space");
      await draft.press("r");
      assert.equal(await page.evaluate(() => window.spy.calls), 0);
      await page.evaluate(() => { window.spy.timeJump = 60001; window.spy.accelerate = true; });
      await active();
      await wait(() => document.querySelector('[aria-label="录音计时"]')?.textContent.includes("/ 1:30"));
      await page.getByRole("heading", { name: "你的回答" }).waitFor();
      await micOff();
      assert.ok((await page.evaluate(() => window.spy.limits)).includes(90000));

      // The scored answer uses the selection from the beginning of its recording.
      await page.getByLabel(/prepare/u).uncheck();
      await button("AI 评分和修改建议").click();
      await page.getByText("fixture feedback failure", { exact: true }).waitFor();
      const submit = button("AI 评分和修改建议");
      await submit.evaluate(b => { b.click(); b.click(); });
      await page.getByText("A (13.0)", { exact: true }).waitFor();
      await page.getByText("（prepared）", { exact: false }).waitFor();
      assert.equal(posts.filter(path => path === "/api/speaking/feedback").length, 2);
      const tts = page.waitForRequest(request => new URL(request.url()).pathname === "/api/tts");
      await button("朗读参考回答").click();
      await tts;
      const reward = button("为已用出的词记一次复习");
      await reward.evaluate(b => { b.click(); b.click(); });
      await button("已记入复习").waitFor();
      assert.equal(posts.filter(path => path === "/api/output/reward").length, 1);

      const cueCard = await page.locator(".speaking-cue-card strong").textContent();
      await button("接着练这个话题的 Part 3").click();
      assert.match(await page.locator("#speaking-test .speaking-meta").last().textContent(), /Part 3/u);
      await page.getByText(cueCard, { exact: false }).first().waitFor();
      await button(/雅思口语/u).click();
      await button(/Part 2/u).click();
      await page.getByText("You should say:").waitFor();
      await button("开始准备（1 分钟）").click();
      await page.getByText("准备中").waitFor();
      await button("现在开始说").click();
      await active();
      await wait(() => document.querySelector('[aria-label="录音计时"]')?.textContent.includes("/ 2:00"));
      await page.getByRole("heading", { name: "你的回答" }).waitFor();
      await button(/Part 1/u).click();
      await openRecording("开始回答");
      await page.getByRole("heading", { name: "你的回答" }).waitFor();
      const oldQuestion = await page.locator("#speaking-test .speaking-prompt").textContent();
      let release;
      let fetched;
      const arrived = new Promise(resolve => { fetched = resolve; });
      const defer = new Promise(resolve => { release = resolve; });
      const late = async route => {
        const response = await route.fetch();
        fetched();
        await defer;
        await route.fulfill({ response }).catch(() => {});
      };
      await page.route("**/api/speaking/feedback", late);
      await button("AI 评分和修改建议").click();
      await arrived;
      await button("下一题").click();
      assert.notEqual(await page.locator("#speaking-test .speaking-prompt").textContent(), oldQuestion);
      release();
      await page.unroute("**/api/speaking/feedback", late);
      await page.waitForTimeout(300);
      assert.equal(await page.locator("#speaking-test").getByText("估计总评", { exact: false }).count(), 0);

      await switchTab("练习记录");
      await button(/Legacy practice question/u).click();
      await page.getByText("This is a legacy sample.", { exact: true }).waitFor();
      const historyAudio = page.getByLabel("历史录音");
      assert.match(await historyAudio.getAttribute("src"), /0123456789abcdef.wav$/);
      await historyAudio.evaluate(audio => audio.play());
      await wait(() => !document.querySelector("audio[aria-label='历史录音']").paused);
      await button(/A \(13\.0\)/u).click();
      await button("已记入复习").waitFor();
      await page.reload();
      await button(/A \(13\.0\)/u).click();
      assert.ok(await button("已记入复习").isDisabled());
      assert.equal(posts.filter(path => path === "/api/output/reward").length, 1);
      const history = (await readAPI("/api/speaking")).tests;
      assert.ok(history.some(item => item.mode === "ielts" && item.question === oldQuestion));
    } else if (scenario === "background") {
      // Hidden page must not start a new recording.
      await button("开始跟读").waitFor();
      await setHidden(true);
      const calls0 = await page.evaluate(() => window.spy.calls);
      await button("开始跟读").click();
      await page.getByText(/页面在后台/u).waitFor();
      assert.equal(await page.evaluate(() => window.spy.calls), calls0, "hidden start must not request the microphone");
      await setHidden(false);

      // Permission resolving after the page hides must release every track and never record.
      await page.evaluate(() => { window.spy.hold = true; });
      await button("开始跟读").click();
      await wait(() => Boolean(window.releaseMicrophone));
      assert.equal(await page.evaluate(() => window.spy.calls), calls0 + 1);
      await setHidden(true);
      await page.evaluate(() => { window.spy.hold = false; window.releaseMicrophone(); });
      await micOff();
      await page.getByText(/录音已取消/u).waitFor();
      assert.equal(posts.filter(path => path === "/api/speaking/recognize").length, 0, "hidden permission result never records");
      await setHidden(false);

      // Foreground recording still works after the background cancellations.
      await openRecording("开始跟读");
      await stop();
      await page.locator("#speaking-shadow").getByText("识别文本匹配").waitFor();
      await micOff();

      // Part 2 prep countdown ending while hidden must not auto-start recording.
      await switchTab("口语模考");
      await button(/Part 2/u).click();
      await page.getByText("Key points:").waitFor();
      await button("开始准备（1 分钟）").click();
      await page.getByText("剩余 60 秒", { exact: false }).waitFor();
      const calls1 = await page.evaluate(() => window.spy.calls);
      await setHidden(true);
      await page.getByText(/准备已取消/u).waitFor();
      await page.evaluate(() => { window.spy.timeJump = 61000; });
      await page.waitForTimeout(400);
      assert.equal(await page.evaluate(() => window.spy.calls), calls1, "background prep-end must not open the microphone");
      await setHidden(false);
      await page.evaluate(() => { window.spy.timeJump = 0; });

      // A committed ASR request keeps running when the page hides mid-flight.
      await switchTab("跟读打分");
      await page.getByText("The students organised their presentation before the seminar.").waitFor();
      let releaseAsr;
      let asrArrived;
      const asrPending = new Promise(resolve => { asrArrived = resolve; });
      const asrGate = new Promise(resolve => { releaseAsr = resolve; });
      const slowAsr = async route => {
        const response = await route.fetch();
        asrArrived();
        await asrGate;
        await route.fulfill({ response }).catch(() => {});
      };
      await page.route("**/api/speaking/recognize", slowAsr);
      await openRecording("再读一遍");
      await stop();
      await asrPending;
      await micOff();
      await setHidden(true);
      await setHidden(false);
      releaseAsr();
      await page.unroute("**/api/speaking/recognize", slowAsr);
      await page.locator("#speaking-shadow").getByText("识别文本匹配").waitFor();
      await micOff();

    } else if (scenario === "lifecycle") {
      await button("开始跟读").waitFor();
      await page.evaluate(() => { window.spy.denied = true; });
      await button("开始跟读").click();
      await page.getByText(/没有麦克风权限/u).waitFor();
      await page.evaluate(() => { window.spy.denied = false; window.spy.hold = true; });
      const start = button("开始跟读");
      await start.evaluate(b => { b.click(); b.click(); });
      await wait(() => Boolean(window.releaseMicrophone));
      assert.equal(await page.evaluate(() => window.spy.calls), 2, "rapid start issued a single permission request");
      await switchTab("口语模考");
      await page.evaluate(() => { window.spy.hold = false; window.releaseMicrophone(); });
      await micOff();
      assert.equal(posts.filter(path => path === "/api/speaking/recognize").length, 0);

      await button(/Part 2/u).click();
      await button("开始准备（1 分钟）").click();
      await page.getByText("准备中").waitFor();
      await button(/Part 1/u).click();
      await page.evaluate(() => { window.spy.timeJump = 61000; });
      await page.waitForTimeout(350);
      assert.equal(await page.evaluate(() => window.spy.calls), 2, "cancelled prep never opens the microphone");
      await openRecording("开始回答");
      await button(/雅思口语/u).click();
      await micOff();
      assert.equal(posts.filter(path => path === "/api/speaking/recognize").length, 0);

      await switchTab("跟读打分");
      let release;
      let arrived;
      const pending = new Promise(resolve => { arrived = resolve; });
      const gate = new Promise(resolve => { release = resolve; });
      const slowAsr = async route => {
        const response = await route.fetch();
        arrived();
        await gate;
        await route.fulfill({ response }).catch(() => {});
      };
      await page.route("**/api/speaking/recognize", slowAsr);
      await openRecording("开始跟读");
      await stop();
      await pending;
      await micOff();
      await button("分级阅读句子").click();
      await page.getByText("分级阅读 · Fixture periodical").waitFor();
      release();
      await page.unroute("**/api/speaking/recognize", slowAsr);
      await page.waitForTimeout(350);
      assert.equal(await page.locator("#speaking-shadow .speaking-result").count(), 0);
      assert.equal(posts.filter(path => path === "/api/speaking/shadow").length, 0);

      await page.route("**/api/speaking/recognize", route => route.fulfill({ status: 500, json: { error: "fixture recognition failure" } }));
      await page.evaluate(() => { window.spy.accelerate = true; });
      await openRecording("开始跟读");
      await page.getByText("fixture recognition failure", { exact: true }).waitFor();
      await micOff();
      assert.ok((await page.evaluate(() => window.spy.limits)).includes(30000));
      await button("我的录音").click();
      await wait(() => window.spy.made.length > 0);

      await page.evaluate(() => { window.spy.accelerate = false; });
      await openRecording("再读一遍");
      await page.evaluate(() => { location.hash = "#/settings/services"; });
      await page.locator("#asr-model").waitFor();
      await micOff();
      assert.equal(await page.locator("#asr-model").inputValue(), "small");
      const savedAsr = page.waitForResponse(response => new URL(response.url()).pathname === "/api/asr" &&
        response.request().method() === "POST" && response.ok());
      await page.locator("#asr-model").selectOption("medium");
      await savedAsr;
      assert.equal((await readAPI("/api/asr")).model, "medium");
      assert.ok(await page.evaluate(() => window.spy.made.every(url => window.spy.released.includes(url))));
      assert.equal(await page.getByTestId("modern-speaking").count(), 0);
      assert.equal(posts.filter(path => path === "/api/speaking/recognize").length, 2);
    }
    assert.deepEqual(unexpected, [], "unexpected browser errors");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exit(1); });
'''
