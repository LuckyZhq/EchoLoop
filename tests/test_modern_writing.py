"""Production React writing workflows with Chromium, real HTTP and isolated history."""
import json
import os
import subprocess
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from echoloop import config, i18n, placement, server, settings, speaking, translate, words, writing
from test_knowledge_frontend import CHROME, STATIC
from test_modern_data_settings import NODE, playwright_path

SHARED_ID = "ab0123456789"
UNSAFE = '<img src=x onerror="window.writingInjected=1">'


@pytest.fixture
def live_writing(tmp_path, monkeypatch):
    library = tmp_path / "library"
    library.mkdir()
    for module in [config, i18n, placement, server, speaking]:
        monkeypatch.setattr(module, "LIBRARY_DIR", library)
    monkeypatch.setattr(writing, "WRITING_DIR", library / "writing")
    monkeypatch.setattr(settings, "SETTINGS_PATH", library / "settings.json")
    monkeypatch.setattr(i18n, "SETTINGS_PATH", library / "language.json")
    monkeypatch.setattr(placement, "PROFILE_PATH", library / "profile.json")
    monkeypatch.setattr(speaking, "SPEAKING_DIR", library / "speaking")
    monkeypatch.setattr(speaking, "HISTORY_PATH", library / "speaking" / "history.json")
    monkeypatch.setattr(words, "path", lambda: library / "words.json")
    monkeypatch.setattr(words, "sentences_path", lambda: library / "sentences.json")
    i18n.save({"ui": "zh-CN", "native": "zh-CN"})
    server.save_json(settings.SETTINGS_PATH, {"engine": "api", "base_url": "http://127.0.0.1:9", "model": "fixture"})
    for word in ["analyze", "resilient", "prepare"]:
        words.add({"en": word, "zh": "示例词", "type": "word"}, "article")
    words.add_sentence({"text": "Practice makes perfect.", "zh": "熟能生巧。"})
    chart_task = writing.tasks()["task1"][0]
    writing.save({
        "id": SHARED_ID, "kind": "task1", "taskId": chart_task["id"], "chart": chart_task["chart"],
        "prompt": chart_task["prompt"], "essay": "Old writing history without corrections.", "words": 6,
        "seconds": None, "result": {"overall": 7, "rewrite": "Historical model answer.",
                                     "usedTargetWords": [{"word": "analyze", "matched": "analyzed"}]},
    })
    speaking.add_history({
        "id": SHARED_ID, "kind": "test", "part": 1, "mode": "ielts", "question": "Shared ID speaking practice?",
        "transcript": "I analyzed the article.", "result": {"overall": 7, "sample": "Historical speaking answer.",
                                                           "usedTargetWords": [{"word": "analyze", "matched": "analyzed"}]},
    })
    messages = []

    def model(source, _settings, instructions, **options):
        data = json.loads(source)
        messages.append((data, instructions, options))
        if "recoverable" in data["response"] and sum("recoverable" in item[0]["response"] for item in messages) == 1:
            raise RuntimeError("fixture writing failure")
        cet = "CET-6" in instructions
        criteria = next(names for names in writing.CRITERIA.values() if names[0] in instructions)
        return json.dumps({
            "overall": 12.5 if cet else 6.5,
            "criteria": [{"name": criterion, "band": 12 if cet else 6, "comment": "Criterion & detail."}
                         for criterion in criteria],
            "summary": "Fixture summary " + UNSAFE, "strengths": ["Clear ideas."], "improve": ["Add evidence."],
            "corrections": [
                {"original": "I analyzed.", "better": UNSAFE, "why": "First occurrence."},
                {"original": "I analyzed.", "better": "I examined it.", "why": "Second occurrence."},
                {"original": "analyzed", "better": "examined", "why": "Overlapping suggestion."},
                {"original": "Strange, English", "better": "Natural English", "why": "Punctuation and case."},
                {"original": "unmatched correction", "better": "reference wording", "why": "Keep in list."},
                {"original": "<b>&", "better": "plain text", "why": "Literal markup."},
            ],
            "vocabulary": [{"instead": "good", "try": "effective", "why": "More specific."}],
            "structure": "Connect the clauses.", "rewrite": "Reference first line.\nReference second line.",
        })

    monkeypatch.setattr(translate, "chat", model)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", messages
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


@pytest.mark.parametrize("scenario", ["bank", "draft", "mark", "races"])
def test_modern_writing(live_writing, tmp_path, scenario):
    playwright = playwright_path()
    if not CHROME or not NODE or not playwright:
        pytest.skip("Chromium and Node Playwright are required")
    assert (STATIC / "modern" / "index.html").is_file(), "Build the production frontend before the browser tests"
    base, messages = live_writing
    if scenario == "bank":
        server.save_json(settings.SETTINGS_PATH, {"engine": "local"})
    script = tmp_path / "writing.cjs"
    script.write_text(BROWSER, encoding="utf-8")
    result = subprocess.run([NODE, str(script), base, scenario, SHARED_ID], encoding="utf-8", errors="replace",
                            capture_output=True, timeout=110,
                            env={**os.environ, "TEST_CHROME": CHROME, "TEST_PLAYWRIGHT": str(playwright)})
    assert result.returncode == 0, result.stderr + result.stdout
    if scenario == "mark":
        assert len(messages) == 6, "one model failure plus five saved submissions, including a recovered response"
        assert all(options["purpose"] == "writing" for _, _, options in messages)
        assert len([data for data, _, _ in messages if "data" in data]) == 1
        assert writing.load(SHARED_ID) is None
        assert len(writing.history()) == 5
        assert words.find(words.load(), "analyze")["srs"]["reps"] == 2
    elif scenario == "races":
        assert len(messages) == 4 and len(writing.history()) == 5
    else:
        assert not messages


def test_writing_request_id_concurrent_retry(live_writing, monkeypatch):
    base, messages = live_writing
    arrived, release = threading.Event(), threading.Event()
    model = translate.chat

    def slow_model(*args, **kwargs):
        arrived.set()
        assert release.wait(5), "release the first model request"
        return model(*args, **kwargs)

    monkeypatch.setattr(translate, "chat", slow_model)
    request_id = "1" * 32

    def submit(key, essay="One two three four five " * 8):
        request = urllib.request.Request(
            base + "/api/writing/mark",
            data=json.dumps({"kind": "task2", "prompt": "Question", "essay": essay}).encode(),
            headers={"Content-Type": "application/json", "X-EchoLoop-Writing-Request": key},
        )
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as response:
            return response.code, json.load(response)

    assert submit("../invalid")[0] == 400
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(submit, request_id)
        try:
            assert arrived.wait(5)
            assert submit(request_id)[0] == 409
        finally:
            release.set()
        status, entry = first.result(timeout=8)
    assert status == 200 and entry["id"] == request_id
    assert submit(request_id) == (200, entry)
    assert submit(request_id, essay="Different content " * 20)[0] == 409
    assert len(messages) == 1


BROWSER = r'''
const assert = require("node:assert/strict");
const { chromium } = require(process.env.TEST_PLAYWRIGHT);
const [base, scenario, sharedId] = process.argv.slice(2);
const root = base + "/modern/#/writing";
const tabs = [
  ["cet6_essay", "六级作文", 30], ["cet6_trans", "六级翻译", 30], ["task2", "雅思 Task 2", 40],
  ["task1", "雅思 Task 1 图表", 20], ["letter", "雅思 G 类书信", 20],
];
const unsafe = '<img src=x onerror="window.writingInjected=1">';
const essay = 'I analyzed. I analyzed. STRANGE—english\n<b>& ' + unsafe + "\n" + "Practice improves language skills. ".repeat(11);
const noApiText = "配置 API";
const format = (value, unit) => {
  const number = value.toLocaleString("en-US");
  return unit === "$" ? "$" + number : number + (unit ? (unit === "k" || unit === "%" ? "" : " ") + unit : "");
};
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.TEST_CHROME, headless: true });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.addInitScript(() => {
      window.writingClock = { jump: 0, active: new Set(), scrolls: 0, finished: 0 };
      window.addEventListener("echoloop:writing-history-change", () => window.writingClock.finished++);
      const now = performance.now.bind(performance);
      performance.now = () => now() + window.writingClock.jump;
      const interval = window.setInterval.bind(window), clear = window.clearInterval.bind(window);
      window.setInterval = (callback, ms, ...args) => {
        const id = interval(callback, ms, ...args);
        if (ms === 250) window.writingClock.active.add(id);
        return id;
      };
      window.clearInterval = id => { window.writingClock.active.delete(id); return clear(id); };
      const scroll = Element.prototype.scrollIntoView;
      Element.prototype.scrollIntoView = function(...args) {
        if (this.classList.contains("writing-result-anchor")) window.writingClock.scrolls++;
        return scroll.apply(this, args);
      };
    });
    const pathname = req => new URL(req.url()).pathname;
    const markUrl = "**/api/writing/mark";
    const requests = [];
    page.on("request", request => {
      if (pathname(request) === "/api/writing/mark") requests.push({
        body: request.postDataJSON(), id: request.headers()["x-echoloop-writing-request"],
      });
    });
    const button = name => page.getByRole("button", { name, exact: true });
    const writingPage = page.getByTestId("modern-writing");
    const input = () => page.getByRole("textbox", { name: /你的作文|你的英文译文/ });
    const prompt = () => page.getByRole("textbox", { name: /自选题目|翻译原文/ });
    const timer = page.getByRole("timer", { name: "写作计时" });
    const feedback = page.getByRole("region", { name: "AI 批改结果" });
    const rewardName = "为已用出的词记一次复习";
    const bank = page.locator(".writing-task[data-writing-task]:not([data-writing-task=''])");
    const own = () => page.locator(".writing-task[data-writing-task='']").click();
    const openTab = name => button(name).click();
    const back = () => button("← 换一道题").click();
    const get = async path => {
      const response = await context.request.get(base + path);
      assert.ok(response.ok(), path);
      return response.json();
    };
    const until = async (check, message) => {
      for (let i = 0; i < 60; i++) {
        if (await check()) return;
        await new Promise(resolve => setTimeout(resolve, 40));
      }
      assert.fail(message);
    };
    const go = async () => { await page.goto(root); await button("我的练习").waitFor(); };
    const data = await get("/api/writing");
    async function verifyChart(chart, expected) {
      await chart.locator("figcaption").waitFor();
      assert.ok((await chart.locator("figcaption").textContent()).includes(expected.title));
      if (expected.kind !== "table") {
        await chart.getByText("查看图表数值").click();
        const values = await chart.locator(expected.kind === "bar" ? "svg rect title" : "svg circle title").allTextContents();
        assert.deepEqual(values, expected.series.flatMap(series => series.values.map((value, i) =>
          series.name + " · " + expected.categories[i] + ": " + format(value, expected.unit))));
      }
      assert.deepEqual(await chart.locator("thead th").allTextContents(), ["类别", ...expected.series.map(series => series.name)]);
      const rows = chart.locator("tbody tr");
      assert.deepEqual(await rows.locator("th").allTextContents(), expected.categories);
      assert.deepEqual(await rows.locator("td").allTextContents(), expected.categories.flatMap((_, i) =>
        expected.series.map(series => format(series.values[i], expected.unit))));
      assert.equal(await chart.locator("[d*='NaN'], [y*='NaN'], [cy*='NaN'], [height*='NaN']").count(), 0);
    }
    if (scenario === "bank") {
      await page.goto(base + "/modern/");
      await page.getByRole("main").getByRole("link", { name: "写作与翻译", exact: true }).click();
      await button("我的练习").waitFor();
      assert.equal(page.url(), root);
      assert.equal(await page.getByRole("navigation", { name: "主要导航" }).getByRole("link", { name: "写作与翻译" }).getAttribute("aria-current"), "page");
      assert.equal(data.hasApi, false);
      await page.getByRole("link", { name: noApiText }).waitFor();
      assert.equal(await writingPage.getByRole("navigation", { name: "练习题型" }).getByRole("button").count(), 6);
      for (const [kind, label, minutes] of tabs) {
        await openTab(label);
        const items = data.tasks[kind === "letter" ? "letters" : kind];
        assert.equal(await bank.count(), items.length);
        assert.match(await bank.first().textContent(), new RegExp(minutes + " 分钟"));
        assert.match(await bank.first().textContent(), kind === "cet6_trans" ? /段落汉译英/ : new RegExp(data.minWords[kind] + " 词"));
      }
      await page.setViewportSize({ width: 390, height: 840 });
      await openTab(tabs[3][1]);
      for (const task of data.tasks.task1) {
        await bank.filter({ hasText: task.prompt.split("\n")[0] }).click();
        assert.ok(await button("提交批改").isDisabled());
        await verifyChart(page.locator(".writing-chart"), task.chart);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        if (task.chart.kind !== "table") {
          assert.ok(await page.locator(".writing-plot-scroll").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
        }
        await back();
      }
      await openTab("我的练习");
      await page.route("**/api/writing/" + sharedId, route => route.fulfill({
        status: 503, json: { error: "练习详情读取失败" },
      }), {times: 1});
      await page.locator(".writing-history-item").first().click();
      await page.getByRole("alert").getByText("练习详情读取失败").waitFor();
      await button("重试").click();
      await verifyChart(page.locator(".writing-chart"), data.tasks.task1[0].chart);
      await feedback.getByText("Old writing history without corrections.").waitFor();
      assert.equal(await writingPage.getByRole("link", { name: "使用旧版写作与翻译" }).getAttribute("href"), "/writing");
      await page.goto(base + "/writing");
      await page.locator("#tabs").waitFor();
      assert.equal(page.url(), base + "/writing");

      let mode = 0;
      const zero = {kind: "bar", title: "Zero results", unit: "%", categories: ["A", "B"], series: [
        {name: "Series 1", values: [0, 0]}, {name: "Series 2", values: [0, 0]},
      ]};
      const equal = {...zero, kind: "line", title: "Equal values", series: [{name: "Series 1", values: [5, 5]}]};
      const variants = [{ id: "zero", prompt: "Zero data fixture", chart: zero }, { id: "equal", prompt: "Equal data fixture", chart: equal }];
      await page.route("**/api/writing", route => mode++ === 0
        ? route.fulfill({ status: 503, json: { error: "题库读取失败" } })
        : route.fulfill({ json: {...data, hasApi: false, tasks: {task1: variants}, history: []} }));
      await page.goto(root);
      await writingPage.getByRole("alert").getByText("题库读取失败").waitFor();
      await button("重试").click();
      await openTab("六级作文");
      await page.getByText("这个题型暂无题目").waitFor();
      await own();
      await page.getByRole("link", { name: noApiText }).waitFor();
      assert.ok(await button("提交批改").isDisabled());
      await openTab(tabs[3][1]);
      for (const variant of variants) {
        await bank.filter({ hasText: variant.prompt }).click();
        await verifyChart(page.locator(".writing-chart"), variant.chart);
        await back();
      }
      await openTab("我的练习");
      await page.getByText("还没有批改过的作文或翻译。").waitFor();
    } else if (scenario === "draft") {
      await page.goto(base + "/writing");
      for (const [kind] of tabs) {
        await page.locator(`[data-tab="${kind}"]`).click();
        await page.locator("[data-task]").first().click();
        await page.locator("#essay").fill("legacy bank " + kind);
        await page.locator("#back").click();
        await page.locator(`[data-own="${kind}"]`).click();
        await page.locator("#ownPrompt").fill("旧版题目 " + kind);
        await page.locator("#essay").fill("legacy own " + kind);
      }
      await go();
      assert.equal(await button("雅思 G 类书信").getAttribute("aria-pressed"), "true");
      for (const [kind, label, minutes] of tabs) {
        await openTab(label);
        assert.match(await bank.first().textContent(), /有草稿/);
        await bank.first().click();
        assert.equal(await input().inputValue(), "legacy bank " + kind);
        assert.equal(await timer.textContent(), "限时 " + minutes + ":00");
        await back();
        assert.ok(await bank.first().evaluate(element => element === document.activeElement));
        await bank.nth(1).click();
        assert.equal(await input().inputValue(), "");
        await back();
        await own();
        assert.equal(await input().inputValue(), "legacy own " + kind);
        assert.equal(await prompt().inputValue(), "旧版题目 " + kind);
        await prompt().fill("新版题目 " + kind);
        await input().fill("React own " + kind);
      }
      await input().fill("It’s a well-known 2026 fact: John's 5 goals.");
      assert.match(await page.locator("#writing-word-count").textContent(), /^8 词 \/ 150 词/);
      await until(async () => (await timer.textContent()).startsWith("剩余"), "first input starts clock");
      await page.evaluate(() => { window.writingClock.jump = 1203000; });
      await until(async () => (await timer.textContent()).startsWith("超时"), "elapsed time uses a monotonic clock");
      assert.equal(await page.evaluate(() => window.writingClock.active.size), 1);
      await input().evaluate(el => {
        el.dispatchEvent(new CompositionEvent("compositionstart", { bubbles: true }));
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(el, "React IME 写作");
        el.dispatchEvent(new InputEvent("input", { bubbles: true, data: "写作", isComposing: true }));
        el.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true, data: "写作" }));
      });
      await back();
      await until(() => page.evaluate(() => window.writingClock.active.size === 0), "leaving editor clears its interval");
      await own();
      assert.equal(await input().inputValue(), "React IME 写作");
      assert.equal(await timer.textContent(), "限时 20:00");
      await page.reload();
      await own();
      assert.equal(await input().inputValue(), "React IME 写作");
      const prefRefresh = page.waitForResponse(response => pathname(response) === "/api/writing" && response.ok());
      await page.evaluate(() => {
        localStorage.setItem("writingTab", "task2");
        window.dispatchEvent(new Event("focus"));
      });
      await prefRefresh;
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert.equal(await page.evaluate(() => localStorage.getItem("writingTab")), "task2");
      await input().fill("Immediate navigation saves this.");
      await page.evaluate(() => { location.hash = "#/home"; });
      await until(() => page.evaluate(() => window.writingClock.active.size === 0), "leaving route clears its interval");
      await page.goto(base + "/writing");
      for (const [kind] of tabs) {
        await page.locator(`[data-tab="${kind}"]`).click();
        await page.locator(`[data-own="${kind}"]`).click();
        assert.equal(await page.locator("#ownPrompt").inputValue(), "新版题目 " + kind);
        assert.equal(await page.locator("#essay").inputValue(), kind === "letter" ? "Immediate navigation saves this." : "React own " + kind);
      }
      const noStorage = await context.newPage();
      await noStorage.addInitScript(() => {
        Storage.prototype.getItem = () => { throw new Error("fixture private storage"); };
        Storage.prototype.setItem = () => { throw new Error("fixture private storage"); };
      });
      await noStorage.goto(root);
      await noStorage.locator(".writing-task[data-writing-task='']").click();
      await noStorage.getByRole("textbox", { name: "自选题目" }).fill("Storage disabled.");
      await noStorage.getByRole("textbox", { name: "你的作文" }).fill("Still editable.");
      await noStorage.getByText("浏览器存储不可用，草稿仅保留在当前编辑器。").waitFor();
      await noStorage.close();
    } else if (scenario === "mark") {
      await go();
      await own();
      await button("提交批改").click();
      await writingPage.getByRole("alert").getByText("请先粘贴题目。").waitFor();
      await prompt().fill("A custom essay prompt.");
      await input().fill("too short");
      await button("提交批改").click();
      await page.getByText("至少写 40 个词再批改。").waitFor();
      assert.equal(requests.length, 0);
      await page.getByText("Practice makes perfect.", { exact: true }).waitFor();
      const targets = page.waitForRequest(request => pathname(request) === "/api/output/targets");
      await button("换一批").click();
      assert.match((await targets).url(), /limitWords=5&limitSentences=2/);
      await page.getByLabel(/prepare/).uncheck();
      await input().fill("recoverable " + essay);
      await button("提交批改").click();
      await page.getByText(/fixture writing failure/).waitFor();
      await button("提交批改").evaluate(el => { el.click(); el.click(); });
      await feedback.getByRole("heading", { name: "AI 估计得分 12.5/15" }).waitFor();
      assert.equal(requests.length, 2);
      assert.equal(requests[0].id, requests[1].id);
      assert.deepEqual(requests[0].body, requests[1].body);
      assert.deepEqual([...requests[1].body.targetWords].sort(), ["analyze", "resilient"]);
      await feedback.getByText("折合 88.8 / 106.5", { exact: false }).waitFor();
      await feedback.getByText("命中 1 / 2", { exact: false }).waitFor();
      await feedback.getByText(/（analyzed）/).waitFor();
      await feedback.getByText("未使用 resilient").waitFor();
      const marks = feedback.locator(".writing-marked mark");
      assert.deepEqual(await marks.allTextContents(), ["I analyzed.1", "I analyzed.2", "STRANGE—english4", "<b>&6"]);
      assert.equal(await marks.first().getAttribute("title"), unsafe);
      await feedback.getByText("Overlap", { exact: false }).first().waitFor();
      await feedback.getByText("unmatched correction").waitFor();
      await feedback.getByText("14 分参考作文").click();
      await feedback.getByText(/Reference second line/).waitFor();
      assert.equal(await feedback.locator("img, script, iframe").count(), 0);
      assert.equal(await page.evaluate(() => window.writingInjected), undefined);
      assert.equal(await page.evaluate(() => window.writingClock.active.size), 0);

      for (const [kind, label] of tabs.slice(1)) {
        await openTab(label);
        await bank.first().click();
        if (kind === "cet6_trans") {
          await input().fill("only twenty words ".repeat(7));
          await button("提交批改").click();
          await page.getByText("至少写 25 个词再批改。").waitFor();
          assert.equal(await page.locator("#writing-word-count").textContent(), "21 词 · 批改至少 25 词（还差 4 词）");
          await input().fill("One two three four five ".repeat(5));
        } else {
          await input().fill(essay);
        }
        if (kind === "task2") {
          const lost = async route => { const response = await route.fetch(); assert.ok(response.ok()); await route.abort(); };
          await page.route(markUrl, lost, {times: 1});
          await button("提交批改").click();
          await page.getByText(/可重试，或到「我的练习」查看已保存/).waitFor();
          const original = requests.at(-1);
          assert.ok(await get("/api/writing/" + original.id));
          await button("提交批改").click();
          await feedback.getByRole("heading", { name: "AI 估计得分 6.5/9" }).waitFor();
          assert.deepEqual(requests.at(-1), original);
        } else {
          await button("提交批改").click();
          await feedback.getByRole("heading", { name: kind === "cet6_trans" ? "AI 估计得分 12.5/15" : "AI 估计得分 6.5/9" }).waitFor();
        }
        assert.equal(requests.at(-1).body.kind, kind);
      }
      const history = (await get("/api/writing")).history;
      assert.equal(history.length, 6);
      const task1 = history.find(item => item.kind === "task1" && item.id !== sharedId);
      assert.deepEqual((await get("/api/writing/" + task1.id)).chart, data.tasks.task1[0].chart);
      await openTab("我的练习");
      const old = page.locator(".writing-history-item").filter({ hasText: "7.0/9" });
      await old.click();
      await feedback.getByText("Old writing history without corrections.").waitFor();
      let rewards = 0;
      context.on("request", request => { if (pathname(request) === "/api/output/reward") rewards++; });
      const second = await context.newPage();
      await second.goto(root);
      await second.locator(".writing-history-item").filter({ hasText: "7.0/9" }).click();
      const reward = second.getByRole("button", { name: rewardName });
      await reward.waitFor();
      await Promise.all([
        button(rewardName).evaluate(el => { el.click(); el.click(); }),
        reward.evaluate(el => el.click()),
      ]);
      await button("已记入复习").waitFor();
      await second.getByRole("button", { name: "已记入复习" }).waitFor();
      assert.equal(rewards, 1);
      await page.reload();
      await old.click();
      assert.ok(await button("已记入复习").isDisabled());
      await second.goto(base + "/modern/#/speaking");
      await second.getByRole("button", { name: "练习记录" }).click();
      await second.getByRole("button", { name: /Shared ID speaking practice/ }).click();
      await reward.click();
      await second.getByRole("button", { name: "已记入复习" }).waitFor();
      assert.equal(rewards, 2);
      assert.deepEqual(await second.evaluate(id => [localStorage.getItem("writingReward:" + id), localStorage.getItem("speakingReward:" + id)], sharedId), ["1", "1"]);
      await second.close();

      const row = page.locator(".writing-history-list li").filter({ has: old });
      const del = row.getByRole("button", { name: "删除这篇练习" });
      await del.click();
      await page.getByRole("dialog").getByRole("button", { name: "取消" }).click();
      await del.waitFor();
      assert.equal(await del.count(), 1);
      await page.route("**/api/writing/" + sharedId, route => route.request().method() === "DELETE"
        ? route.fulfill({ status: 503, json: { error: "fixture delete failure" } }) : route.continue(), {times: 1});
      await del.click();
      await page.getByRole("dialog").getByRole("button", { name: "删除", exact: true }).click();
      await page.getByRole("alert").getByText("fixture delete failure").waitFor();
      await del.waitFor();
      assert.equal(await del.count(), 1);
      await del.click();
      await page.getByRole("dialog").getByRole("button", { name: "删除", exact: true }).click();
      await old.waitFor({ state: "detached" });
      assert.equal((await get("/api/writing")).history.length, 5);
      assert.ok(await page.evaluate(() => localStorage.getItem("essayDraft:own-cet6_essay").includes("recoverable")));
    } else if (scenario === "races") {
      await go();
      await bank.first().click();
      await input().fill("old submission " + essay);
      function deferNext() {
        let arrived, release;
        const saved = new Promise(resolve => { arrived = resolve; });
        const gate = new Promise(resolve => { release = resolve; });
        const installed = page.route(markUrl, async route => {
          const response = await route.fetch();
          assert.ok(response.ok());
          arrived(await response.json());
          await gate;
          await route.fulfill({ response }).catch(() => {});
        }, {times: 1});
        return {saved, release, installed};
      }
      const old = deferNext();
      await old.installed;
      await button("提交批改").click();
      const oldEntry = await old.saved;
      await openTab("雅思 Task 2");
      await bank.first().click();
      await input().fill("new submission " + essay);
      await button("提交批改").click();
      await feedback.getByRole("heading", { name: "AI 估计得分 6.5/9" }).waitFor();
      const scrolls = await page.evaluate(() => window.writingClock.scrolls);
      old.release();
      await until(() => page.evaluate(() => window.writingClock.finished === 2), "both network callbacks completed");
      await until(() => page.evaluate(() => window.writingClock.active.size === 0), "new submission stopped its own timer");
      assert.match(await feedback.locator(".writing-marked").textContent(), /^new submission/);
      assert.equal(await page.evaluate(() => window.writingClock.scrolls), scrolls);
      assert.match((await get("/api/writing/" + oldEntry.id)).essay, /^old submission/);

      const edit = deferNext();
      await edit.installed;
      await input().fill("submitted text " + essay);
      await button("提交批改").click();
      await edit.saved;
      await input().fill("continued edits after click");
      const request = requests.at(-1);
      await page.getByLabel(/analyze/).uncheck();
      edit.release();
      await page.getByText("提交版本已批改，当前草稿已保留。").waitFor();
      assert.equal(await input().inputValue(), "continued edits after click");
      assert.match(await feedback.locator(".writing-marked").textContent(), /^submitted text/);
      assert.ok(request.body.targetWords.includes("analyze"));
      assert.equal(await page.evaluate(() => window.writingClock.active.size), 1);
      assert.equal(await page.evaluate(() => window.writingClock.scrolls), scrolls);

      const leave = deferNext();
      await leave.installed;
      await input().fill("before leaving " + essay);
      await button("提交批改").click();
      const persisted = await leave.saved;
      await page.evaluate(() => { location.hash = "#/home"; });
      await writingPage.waitFor({ state: "detached" });
      await page.evaluate(() => { location.hash = "#/writing"; });
      await button("我的练习").waitFor();
      await bank.first().click();
      assert.equal(await input().inputValue(), "before leaving " + essay);
      await input().fill("new session");
      leave.release();
      await until(() => page.evaluate(() => window.writingClock.finished === 4), "late callback after route reentry completed");
      assert.equal(await input().inputValue(), "new session");
      assert.equal(await page.evaluate(() => window.writingClock.active.size), 1);
      assert.equal(await feedback.count(), 0);
      await openTab("我的练习");
      assert.equal(await feedback.count(), 0);
      assert.equal(await page.evaluate(() => window.writingClock.scrolls), scrolls);
      assert.match((await get("/api/writing/" + persisted.id)).essay, /^before leaving/);
      assert.equal((await get("/api/writing")).history.length, 5);
    }
    assert.deepEqual(errors, [], "unexpected browser page errors");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exit(1); });
'''
