"""React player acceptance against isolated HTTP storage and real Chromium media."""
import base64
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from echoloop import config, i18n, pipeline, placement, plan, sentence, server, settings, storage
from echoloop.annotate import ANNOTATION_VERSION
from test_knowledge_frontend import CHROME, STATIC
from test_modern_data_settings import NODE, playwright_path


PLAYER_ID = "fixture"
AUDIO_ID = "audio"
PERF_ID = "long"
FFMPEG = shutil.which("ffmpeg")


def cue(i, start, end, text, zh, **extra):
    return {"i": i, "start": start, "end": end, "text": text, "zh": zh, "marks": [], "notes": {}, **extra}


@pytest.fixture(scope="session")
def media_files(tmp_path_factory):
    if not FFMPEG:
        pytest.skip("ffmpeg is required to create isolated audio and video")
    directory = tmp_path_factory.mktemp("player-media")
    video, audio = directory / "video.mp4", directory / "video.m4a"
    tone = "sine=frequency=440:sample_rate=24000"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=blue:size=320x180:rate=12", "-f", "lavfi", "-i", tone, "-t", "17",
                    "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-movflags", "+faststart", str(video)], check=True, timeout=25)
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", tone,
                    "-t", "3", "-c:a", "aac", "-movflags", "+faststart", str(audio)], check=True, timeout=20)
    return video, audio


@pytest.fixture
def live_player(tmp_path, monkeypatch, media_files):
    library = tmp_path / "library"
    library.mkdir()
    for module in (config, pipeline, plan, placement, i18n, server):
        monkeypatch.setattr(module, "LIBRARY_DIR", library)
    monkeypatch.setattr(server, "RECENT_PATH", library / "recent.json")
    monkeypatch.setattr(plan, "ACTIVITY_PATH", library / "activity.json")
    monkeypatch.setattr(placement, "PROFILE_PATH", library / "profile.json")
    monkeypatch.setattr(settings, "SETTINGS_PATH", library / "settings.json")
    monkeypatch.setattr(i18n, "SETTINGS_PATH", library / "language.json")
    monkeypatch.setattr(storage, "CONNECTED_SPEECH_CACHE_PATH", tmp_path / "speech.sqlite3")
    i18n.save({"ui": "zh-CN", "native": "en"})
    first = cue(0, 0, 3.2, "Pick it up, curious learner.", "捡起来。", zhLow=True,
                wt=[[0, .2], [.3, .6], [.9, 1.5], [1.9, 2.5], [2.8, 3.1]],
                seg=[{"s": 0, "e": 10, "zh": "捡起来"}, {"s": 12, "e": 27, "zh": "好奇的学习者"}],
                marks=[{"s": 12, "e": 19, "key": "w:curious", "type": "word"},
                       {"s": 0, "e": 10, "key": "p:pick it up", "type": "phrase"}],
                notes={"w:curious": {"en": "curious", "type": "word", "zh": "好奇的", "rank": 5100, "tags": ["六级"]},
                       "p:pick it up": {"en": "pick it up", "type": "phrase", "zh": "捡起来"}})
    cues = [first, cue(1, 4.4, 7.3, "The colour is blue.", "颜色是蓝色的。",
                        words=[{"start": t} for t in [4.4, 4.55, 5.35, 6.1]]),
            cue(2, 8.25, 13.8, "Read another useful sentence.", "再读一句。"),
            cue(3, 14, 16.7, "Try again now.", "现在再试一次。")]
    long_cues = [{**first, "end": 8.9}] + [
        cue(i, 9 + i * .02, 9 + (i + 1) * .02, f"Fixture subtitle number {i}.", "测试字幕。")
        for i in range(1, 1000)
    ]
    poster = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==")
    for vid, listing, file in [
        (PLAYER_ID, cues, media_files[0]), (AUDIO_ID, [], media_files[1]),
        (PERF_ID, long_cues, media_files[0]), ("broken", cues, None),
    ]:
        folder = library / vid
        folder.mkdir()
        if file:
            shutil.copyfile(file, folder / file.name)
        (folder / "thumb.png").write_bytes(poster)
        server.save_json(folder / "data.json", {
            "id": vid, "title": "Fixture " + vid, "video": file.name if file else "video.mp4",
            "annotation": ANNOTATION_VERSION, "duration": 3 if vid == AUDIO_ID else 17,
            "subtitleSource": "whisper", "translator": "api", "translatorModel": "fixture",
            "lang": "en" if vid == AUDIO_ID else "zh-CN", "preview": {"full": 25} if vid == PLAYER_ID else None,
            "uploader": "Fixture author", "url": "https://example.test/media", "cues": listing,
        })
    server.save_json(library / PLAYER_ID / "dictation.json", {
        "1": {"score": .5, "best": .7, "tries": 1}, "3": {"score": .4, "best": .4, "tries": 1}
    })
    server.touch_recent(PLAYER_ID, 1.1)
    monkeypatch.setattr(server, "settings_for_engine", lambda engine, current:
                        settings.TranslationSettings(engine=engine or current.engine))
    monkeypatch.setattr(sentence, "analyze", lambda *args, **kwargs: {
        "source": args[3].engine, "structure": [{"segment": "Pick it up", "role": "谓语"}],
        "vocabulary": [{"word": "curious", "lemma": "curious", "meaning": "好奇的"}],
        "expressions": [{"phrase": "pick it up", "explanation": "捡起来"}],
    })

    jobs = {}
    threads = []
    def translate(vid, _mode):
        job = pipeline.Job(url="fixture", stage="translate", percent=.25)
        jobs[job.id] = job
        attempt = len(jobs)

        def finish():
            time.sleep(.6 if attempt < 3 else 3)
            if attempt == 1:
                job.error, job.stage = "fixture failure", "error"
                return
            path = library / vid / "data.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["lang"] = "en"
            data["cues"][0]["zh"] = "更新后的翻译"
            server.save_json(path, data)
            job.stage = "done"

        thread = threading.Thread(target=finish, daemon=True)
        threads.append(thread)
        thread.start()
        return job

    app = SimpleNamespace(dic=SimpleNamespace(lookup=lambda *_: None),
                          mdx=SimpleNamespace(has_enabled=lambda: True, lookup=lambda *_args, **_kw: [
                              SimpleNamespace(dictionary_id="ldoce", dictionary_name="朗文", key_text="curious",
                                              html="<p>eager to learn</p>")
                          ]), pipeline=SimpleNamespace(jobs=jobs, retranslate=translate))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", library
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
        for worker in threads:
            worker.join(4)


@pytest.mark.parametrize("scenario", ["media", "learning", "lifecycle", "performance", "translation"])
def test_modern_player(live_player, tmp_path, scenario):
    playwright = playwright_path()
    if not CHROME or not NODE or not playwright:
        pytest.skip("Chrome and Node Playwright are required")
    assert (STATIC / "modern" / "index.html").is_file(), "Build frontend before exercising the production assets"
    base, library = live_player
    script = tmp_path / "player.cjs"
    script.write_text(BROWSER, encoding="utf-8")
    result = subprocess.run([NODE, str(script), base, scenario], encoding="utf-8", errors="replace",
                            capture_output=True, timeout=65,
                            env={**os.environ, "TEST_CHROME": CHROME, "TEST_PLAYWRIGHT": str(playwright)})
    assert result.returncode == 0, result.stderr + result.stdout
    if scenario == "learning":
        records = json.loads((library / PLAYER_ID / "dictation.json").read_text(encoding="utf-8"))
        assert records["1"]["score"] == records["1"]["best"] == 1
        assert records["1"]["tries"] == 2
    if scenario == "lifecycle":
        days = json.loads((library / "activity.json").read_text(encoding="utf-8"))
        assert 1.1 <= sum(day.get("listen", 0) for day in days.values()) <= 2.4

BROWSER = r'''
const assert = require("node:assert/strict");
const { chromium } = require(process.env.TEST_PLAYWRIGHT);
const [base, scenario] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.TEST_CHROME, headless: true,
    args: ["--autoplay-policy=no-user-gesture-required"],
  });
  try {
    const context = await browser.newContext({ viewport: { width: 1330, height: 900 }, acceptDownloads: true });
    const page = await context.newPage();
    page.setDefaultTimeout(7500);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const video = page.locator(".player-stage video");
    const caption = page.locator(".player-caption");
    const transport = page.locator(".player-transport");
    const current = page.locator('.player-cue[data-active="true"]');
    const button = text => page.getByRole("button", { name: text, exact: true });
    const key = key => page.locator("body").evaluate((element, key) => {
      element.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    }, key);
    const wait = (fn, arg) => page.waitForFunction(fn, arg, { timeout: 7500 });
    const go = async (id, query = "") => page.goto(base + "/modern/#/player/" + id + query);
    const nav = async hash => page.evaluate(hash => { location.hash = hash; }, hash);
    const ready = async () => wait(() => document.querySelector(".player-stage video")?.readyState >= 1);
    const time = () => video.evaluate(v => v.currentTime);
    const at = expected => wait(t => {
      const v = document.querySelector(".player-stage video");
      return v?.readyState >= 1 && !v.seeking && Math.abs(v.currentTime - t) < .13;
    }, expected);
    const seek = async t => { await video.evaluate((v, t) => { v.currentTime = t; }, t); await at(t); };
    const active = async i => {
      await page.locator('.player-cue[data-active="true"][data-cue="' + i + '"]').waitFor();
      assert.equal(await current.getAttribute("aria-current"), "true");
    };
    const api = async path => (await page.request.get(base + path)).json();
    const paused = () => wait(() => document.querySelector("video").paused);
    const unload = async () => { await nav("#/listening"); await page.locator('[data-testid="listening-library"]').waitFor(); };
    const starts = async () => wait(() => { const v = document.querySelector("video"); return !v.paused && v.readyState >= 3; });

    if (scenario === "media") {
      await go("fixture", "?t=0.97");
      await at(.97);
      await active(0);
      const stageBox = await page.locator(".player-stage").boundingBox();
      const transcriptBox = await page.locator(".player-transcript").boundingBox();
      assert.ok(transcriptBox.x >= stageBox.x + stageBox.width, "desktop uses two columns");
      assert.equal((await api("/api/library")).find(v => v.id === "fixture").lastWatchedTime, 1.1, "deep link must not overwrite restore record");
      assert.equal(await caption.locator('.is-spoken[data-k]').getAttribute("data-k"), "2");
      assert.match(await caption.locator(".player-gloss.is-spoken small").textContent(), /捡起来/u);
      assert.equal(await current.locator(".is-spoken").getAttribute("data-k"), "2");
      await button("来源信息").click();
      await page.getByRole("dialog").getByText("Fixture author").waitFor();
      await page.keyboard.press("Escape");
      assert.match(await page.locator(".player-header").textContent(), /试看片段/u);
      await key(" ");
      await starts();
      await wait(() => document.querySelector("video").currentTime > 1.3);
      await key(" ");
      await paused();
      await seek(3.8);
      await active(0);
      assert.equal(await caption.locator(".is-spoken").count(), 0);
      await key("ArrowRight");
      await active(1);
      await key(" ");
      await paused();
      await seek(4.7);
      assert.equal(await caption.locator('.is-spoken[data-k]').getAttribute("data-k"), "1", "legacy words timestamps");
      await seek(9.4);
      await active(2);
      assert.equal(await caption.locator('.is-spoken[data-k]').getAttribute("data-k"), "1", "text-position fallback");
      await key("ArrowLeft");
      await active(1);
      await key(" ");
      await paused();

      await key("p");
      await button("播放 0:00 的字幕").click();
      await starts();
      await paused();
      assert.ok(await time() >= 3.2 && await time() < 3.6, "auto-pause at first cue end");
      await active(0);
      await transport.getByRole("button", { name: "播放", exact: true }).click();
      await active(1);
      await starts();
      await key("l");
      assert.equal(await button("逐句暂停").getAttribute("aria-pressed"), "false");
      await video.evaluate(v => { v.currentTime = 7.12; });
      await wait(() => { const v = document.querySelector("video"); return v.currentTime < 5 && !v.paused; });
      await active(1);
      await key(" ");
      await paused();
      await key("l");
      await page.getByLabel("播放倍速").selectOption("1.25");
      assert.equal(await video.evaluate(v => v.playbackRate), 1.25);

      await key("c");
      assert.equal(await page.locator(".player-cue .player-zh").count(), 0);
      await button("本句双语").click();
      await current.locator(".player-zh").waitFor();
      assert.equal(await page.locator(".player-cue .player-zh").count(), 1);
      await key("g");
      assert.equal(await caption.locator(".player-gloss").count(), 0);
      await key("m");
      assert.equal(await page.locator(".player-cue mark").count(), 0);
      for (const width of [820, 390]) {
        await page.setViewportSize({ width, height: 844 });
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        const stage = await page.locator(".player-stage").boundingBox();
        const pane = await page.locator(".player-transcript").boundingBox();
        assert.ok(pane.y >= stage.y + stage.height);
      }
      await go("audio");
      await ready();
      await caption.getByText("这个视频没有字幕。").waitFor();
      assert.equal(await video.evaluate(v => v.videoWidth), 0);
      assert.match(await video.getAttribute("poster"), /thumb.png$/);
      await transport.getByRole("button", { name: "播放", exact: true }).click();
      await wait(() => document.querySelector("video").currentTime > .1);
      await go("broken");
      await page.getByText("媒体加载失败。").waitFor();
      await go("missing");
      await page.getByText("找不到这个视频。").waitFor();
      await page.goto(base + "/player/fixture?t=1.2");
      await page.locator("#title").getByText("Fixture fixture").waitFor();

    } else if (scenario === "learning") {
      await go("fixture", "?t=0");
      await at(0);
      await caption.locator('mark[data-key="w:curious"]').click();
      let card = page.getByTestId("word-card");
      await card.getByText("好奇的").waitFor();
      await card.getByRole("button", { name: "英英释义" }).click();
      const frame = card.locator("iframe");
      await frame.waitFor();
      assert.equal(await frame.getAttribute("sandbox"), "");
      assert.match(await frame.getAttribute("srcdoc"), /default-src 'none'/);
      await card.frameLocator("iframe").getByText("eager to learn").waitFor();
      await card.getByRole("button", { name: "收藏", exact: true }).click();
      await card.getByRole("button", { name: "已收藏", exact: true }).waitFor();
      assert.ok((await api("/api/vocab")).some(word => word.en === "curious" && word.videoId === "fixture"));
      await page.keyboard.press("Escape");
      await card.waitFor({ state: "hidden" });
      await caption.getByRole("button", { name: "收藏这句" }).click();
      await caption.getByRole("button", { name: "取消收藏这句" }).waitFor();
      assert.ok((await api("/api/sentences")).some(item => item.videoId === "fixture"));
      const other = await context.newPage();
      await other.goto(base + "/modern/#/player/fixture?t=0");
      const otherCaption = other.locator(".player-caption");
      await otherCaption.getByRole("button", { name: "取消收藏这句" }).click();
      await caption.getByRole("button", { name: "收藏这句" }).waitFor();
      await other.close();
      await button("本片词句 2").click();
      await page.locator(".player-focus").getByText("Pick it up, curious learner.").first().waitFor();
      await button("逐句字幕").click();
      await key("v");
      await caption.locator(".cs-token").first().waitFor();
      const ipa = caption.locator(".cs-interactive").first();
      await ipa.click();
      await page.locator(".cs-popover").getByRole("button", { name: /查看规则详解/u }).first().click();
      await page.waitForURL(/#\/knowledge\?rule=/u);
      await go("fixture", "?t=0");
      await at(0);
      await key("v");
      await button("解析").click();
      const dialog = page.getByRole("dialog", { name: "句子解析" });
      await dialog.getByText("谓语").waitFor();
      await dialog.getByRole("button", { name: "curious", exact: true }).click();
      await dialog.getByTestId("word-card").waitFor();
      await page.keyboard.press("Escape");
      await dialog.getByTestId("word-card").waitFor({ state: "hidden" });
      await dialog.getByLabel("解析方式").selectOption("api");
      await dialog.getByText("来源：API 模型").waitFor();
      await dialog.getByRole("button", { name: "重播本句" }).click();
      await starts();
      await paused();
      assert.ok(await time() >= 3.2 && await time() < 3.6, "lesson replay stops at the sentence boundary");
      await dialog.getByRole("button", { name: "关闭", exact: true }).click();
      await button("解析").click();
      await dialog.getByText("来源：API 模型 · 已缓存").waitFor();
      await dialog.getByRole("button", { name: "关闭", exact: true }).click();
      await caption.locator('mark[data-key="w:curious"]').click();
      await page.getByTestId("word-card").getByRole("button", { name: /认识/u }).click();
      await caption.locator('mark[data-key="w:curious"]').waitFor({ state: "detached" });

      await go("fixture", "?t=0&dictate=wrong");
      const field = page.getByRole("textbox", { name: "写下听到的句子" });
      await field.waitFor();
      await active(1);
      assert.ok(await page.getByLabel("只练错句").isChecked());
      assert.equal(await caption.locator("[data-spoken-cue]").count(), 0);
      await key("l");
      assert.equal(await button("单句循环").getAttribute("aria-pressed"), "true");
      await button("0.75× 慢速").click();
      assert.equal(await video.evaluate(v => v.playbackRate), .75);
      await starts();
      await paused();
      assert.ok(await time() >= 7.3 && await time() < 7.6, "dictation must override the loop");
      await button("提示首字母").click();
      assert.match(await page.locator(".player-hint").textContent(), /T__ c_____/u);
      await field.fill("The color is blue.");
      await field.press("Enter");
      await page.getByText("得分 100%").waitFor();
      await button("下一句").last().waitFor();
      await wait(() => document.querySelector(".player-dictation button[type=submit]").textContent === "下一句");
      await field.press("Enter");
      await active(3);
      await button("看答案").click();
      await page.getByText("这次查看未记成绩。").waitFor();
      await field.press("Escape");
      await page.locator(".player-dictation").waitFor({ state: "hidden" });
      await page.reload();
      await field.waitFor();
      await active(3);
      assert.match(await page.locator('.player-cue[data-cue="1"]').textContent(), /100%/u);
      await field.press("Escape");
      const download = page.waitForEvent("download");
      await page.getByLabel("导出字幕").selectOption("bilingual");
      const file = await download;
      const content = require("node:fs").readFileSync(await file.path(), "utf8");
      assert.match(content, /Pick it up, curious learner\./u);
      assert.match(content, /捡起来/u);
      await nav("#/mistakes");
      const mistakesLink = page.getByRole("link", { name: "在视频里重练这些错句" });
      await mistakesLink.waitFor();
      assert.equal(await mistakesLink.getAttribute("href"), "#/player/fixture?t=14&dictate=wrong");
      await mistakesLink.click();
      await active(3);
      await field.waitFor();
    } else if (scenario === "lifecycle") {
      await go("fixture");
      await at(1.1);
      await key(" ");
      await starts();
      await page.waitForTimeout(640);
      await key(" ");
      await paused();
      await page.waitForTimeout(450);
      await seek(0);
      await wait(async () => (await (await fetch("/api/library")).json()).find(v => v.id === "fixture").lastWatchedTime === 0);
      await page.reload();
      await at(0);
      await key(" ");
      await starts();
      await page.waitForTimeout(1400);
      // A stalled media clock, unlike a user's pause, retains the playing intent.
      await video.evaluate(v => v.dispatchEvent(new Event("waiting")));
      await page.waitForTimeout(750);
      const oldMedia = await video.elementHandle();
      await nav("#/player/audio?t=1.2");
      await at(1.2);
      assert.ok(await oldMedia.evaluate(v => !v.isConnected && !v.getAttribute("src") && v.paused));
      await oldMedia.evaluate(v => v.dispatchEvent(new Event("timeupdate")));
      assert.equal(await page.locator(".player-title h1").textContent(), "Fixture audio");
      await nav("#/player/fixture?t=10");
      await at(10);
      await active(2);
      assert.equal(await video.evaluate(v => v.paused), true);
      const background = await context.newPage();
      await background.goto(base + "/modern/#/listening");
      await background.evaluate(() => localStorage.setItem("speed", "1.5"));
      await wait(() => document.querySelector(".player-stage video").playbackRate === 1.5);
      await background.close();
      await seek(12.25);
      await unload();
      await page.locator('.library-title[href="#/player/fixture"]').click();
      await at(12.25);
      await unload();

    } else if (scenario === "performance") {
      await page.addInitScript(() => {
        window.compactCommits = 0;
        window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
          supportsFiber: true, inject: () => 1,
          onCommitFiberRoot: () => window.compactCommits++,
          onPostCommitFiberRoot: () => {}, onCommitFiberUnmount: () => {},
        };
      });
      await go("long", "?t=0");
      await ready();
      await page.locator(".player-cue").last().waitFor({ state: "attached" });
      assert.equal(await page.locator(".player-cue").count(), 1000);
      await page.evaluate(() => {
        window.stableRow = document.getElementById("player-cue-990");
        window.spokenWords = new Set();
        new MutationObserver(() => {
          document.querySelectorAll(".player-caption [data-k].is-spoken")
            .forEach(node => window.spokenWords.add(node.dataset.k));
        }).observe(document.querySelector(".player-caption"), { subtree: true, attributes: true, attributeFilter: ["class"] });
      });
      await key(" ");
      await starts();
      await wait(() => document.querySelector("video").currentTime > .45);
      const baseline = await page.evaluate(() => window.compactCommits);
      assert.ok(baseline > 0, "production React commit observer installed");
      await wait(() => document.querySelector("video").currentTime > 2.3);
      assert.equal(await page.evaluate(() => window.compactCommits), baseline, "media clock caused React commits inside one cue");
      assert.ok(await page.evaluate(() => window.spokenWords.size >= 3), "karaoke actually moved across word boundaries");
      assert.ok(await page.evaluate(() => window.stableRow === document.getElementById("player-cue-990")));
      await key(" ");
      await paused();
      console.log("1000 cues, zero React commits during 1.85 seconds of within-cue playback");

    } else if (scenario === "translation") {
      await page.addInitScript(() => {
        window.streams = [];
        const RealSource = window.EventSource;
        window.EventSource = class extends RealSource {
          constructor(url) { super(url); this.closed = false; window.streams.push(this); }
          close() { this.closed = true; super.close(); }
        };
      });
      await go("fixture", "?t=0");
      await ready();
      await page.getByText(/译文语言为中文，你的母语为English/u).waitFor();
      const begin = async () => {
        await button("重新翻译").click();
        await page.getByRole("dialog").getByRole("button", { name: "重新翻译", exact: true }).click();
      };
      await begin();
      await page.getByText("重新翻译失败：fixture failure").waitFor();
      assert.ok(await page.evaluate(() => window.streams[0].url.endsWith("/stream") && window.streams[0].closed));
      let progress = null;
      page.on("response", response => { if (response.url().endsWith("/stream")) progress = response.status(); });
      await begin();
      await page.getByText("已重新翻译").waitFor();
      assert.equal(progress, 200, "native SSE stream accepted by Python");
      await page.locator(".player-cue").first().getByText("更新后的翻译").waitFor();
      assert.equal(await page.getByText(/译文语言为/u).count(), 0);

      await begin();
      await wait(() => window.streams.length === 3);
      await unload();
      assert.ok(await page.evaluate(() => window.streams[2].closed), "SPA exit closes active subscription");

      await go("fixture");
      await ready();
      let completePost;
      let seenPost;
      const postSeen = new Promise(resolve => { seenPost = resolve; });
      const release = new Promise(resolve => { completePost = resolve; });
      await page.route("**/api/video/fixture/retranslate", async route => {
        seenPost();
        await release;
        await route.fulfill({ json: { id: "late-job" } });
      });
      await begin();
      await postSeen;
      await nav("#/player/audio");
      await ready();
      await page.getByText("Fixture audio", { exact: true }).waitFor();
      completePost();
      await page.waitForTimeout(400);
      assert.equal(await page.evaluate(() => window.streams.length), 3, "late POST must not start another stream");
    }
    assert.deepEqual(errors, [], "unexpected browser errors");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exit(1); });
'''
