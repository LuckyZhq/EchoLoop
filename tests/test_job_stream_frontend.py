import json
import shutil
import subprocess
from pathlib import Path

import pytest

from echoloop import i18n


NODE = shutil.which("node")
MODULE = Path(__file__).resolve().parents[1] / "src/echoloop/static/js/shared/jobs.js"


@pytest.mark.skipif(not NODE, reason="Node is not installed")
def test_subscriptions_and_polling_fallback():
    script = r"""
import assert from "node:assert/strict";
import fs from "node:fs";

const listeners = new Map();
globalThis.window = {
  addEventListener: (name, callback) => listeners.set(name, callback),
  removeEventListener: (name, callback) => { if (listeners.get(name) === callback) listeners.delete(name); },
};
class FakeSource {
  static instances = [];
  constructor(url) { this.url = url; this.events = {}; this.closed = false; FakeSource.instances.push(this); }
  addEventListener(name, callback) { this.events[name] = callback; }
  emit(name, value) { this.events[name]?.({ data: JSON.stringify(value) }); }
  close() { this.closed = true; }
}
globalThis.EventSource = FakeSource;
const source = fs.readFileSync(process.argv[1], "utf8");
const { subscribeJob, waitForJob, subscribeReadingEnrichment } =
  await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

const jobUpdates = [];
let completed;
subscribeJob("with space", { onUpdate: job => jobUpdates.push(job.stage), onDone: job => { completed = job; } });
const jobStream = FakeSource.instances.at(-1);
assert.equal(jobStream.url, "/api/jobs/with%20space/stream");
jobStream.emit("update", { stage: "queued" });
jobStream.emit("update", { stage: "done", videoId: "v1" });
assert.deepEqual(jobUpdates, ["queued", "done"]);
assert.equal(completed.videoId, "v1");
assert.equal(jobStream.closed, true);

const failed = waitForJob("failed");
FakeSource.instances.at(-1).emit("update", { stage: "error", error: "bad job" });
await assert.rejects(failed, /bad job/);

let requests = 0, transient = 0;
globalThis.api = async () => {
  if (++requests === 1) throw new Error("offline");
  return { stage: "done", videoId: "fallback" };
};
const fallbackDone = new Promise(resolve => subscribeJob("fallback", {
  pollInterval: 1, onDone: resolve, onError: () => { transient += 1; },
}));
const brokenStream = FakeSource.instances.at(-1);
brokenStream.onerror();
assert.equal(requests, 0);
brokenStream.onerror();
assert.equal((await fallbackDone).videoId, "fallback");
assert.equal(transient, 1);
assert.equal(brokenStream.closed, true);

globalThis.api = async () => ({ stage: "done", videoId: "closed" });
const closedDone = new Promise(resolve => subscribeJob("closed", { onDone: resolve }));
const closedStream = FakeSource.instances.at(-1);
closedStream.readyState = 2;
closedStream.onerror();
assert.equal((await closedDone).videoId, "closed");

delete globalThis.EventSource;
globalThis.api = async () => { throw Object.assign(new Error("missing"), { status: 404 }); };
await assert.rejects(waitForJob("missing"), /missing/);

globalThis.EventSource = FakeSource;
const states = [];
let settled;
subscribeReadingEnrichment("a/b", { onUpdate: value => states.push(value.content_status), onSettled: value => { settled = value; } });
const readingStream = FakeSource.instances.at(-1);
assert.equal(readingStream.url, "/api/reading/a%2Fb/stream");
readingStream.emit("update", { content_status: "enriched", images_pending: true });
assert.equal(readingStream.closed, false);
readingStream.emit("update", { content_status: "enriched", images_pending: false });
assert.deepEqual(states, ["enriched", "enriched"]);
assert.equal(settled.images_pending, false);
assert.equal(readingStream.closed, true);
assert.equal(listeners.has("pagehide"), false);

subscribeReadingEnrichment("hidden");
const hiddenStream = FakeSource.instances.at(-1);
listeners.get("pagehide")();
assert.equal(hiddenStream.closed, true);
assert.equal(listeners.has("pagehide"), false);

const savedSetTimeout = globalThis.setTimeout, savedClearTimeout = globalThis.clearTimeout;
const timers = [];
globalThis.setTimeout = (callback, delay) => {
  assert.equal(delay, 2500);
  const timer = { callback, cancelled: false };
  timers.push(timer);
  return timer;
};
globalThis.clearTimeout = timer => { if (timer) timer.cancelled = true; };
delete globalThis.EventSource;
let polls = 0, timeout;
globalThis.api = async () => { polls += 1; return { content_status: "raw_ready" }; };
subscribeReadingEnrichment("slow", { onError: error => { timeout = error; } });
for (let index = 0; index < 31; index += 1) {
  const timer = timers.shift();
  assert.ok(timer && !timer.cancelled);
  timer.callback();
  await Promise.resolve();
  await Promise.resolve();
}
assert.equal(polls, 30);
assert.equal(timeout.timeout, true);
assert.equal(listeners.has("pagehide"), false);
globalThis.setTimeout = savedSetTimeout;
globalThis.clearTimeout = savedClearTimeout;
"""
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", script, str(MODULE)],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not NODE, reason="Node is not installed")
def test_localized_modules_parse_in_all_ui_languages():
    files = [MODULE, *(MODULE.parents[1] / "pages" / f"{name}.js"
                       for name in ("index", "player", "reading", "article", "settings"))]
    sources = [
        {"name": f"{file.name}:{lang}", "source": i18n.page(file, lang).decode("utf-8")}
        for lang in i18n.UI_LANGS for file in files
    ]
    script = """
import fs from "node:fs";
import vm from "node:vm";
for (const {name, source} of JSON.parse(fs.readFileSync(0, "utf8"))) {
  try { new vm.SourceTextModule(source); }
  catch (error) { console.error(name + ": " + error.message); process.exitCode = 1; }
}
"""
    result = subprocess.run(
        [NODE, "--experimental-vm-modules", "--input-type=module", "-e", script],
        input=json.dumps(sources), capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == 0, result.stderr
