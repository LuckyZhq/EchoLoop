import { waitForJob } from "/static/js/shared/jobs.js";
import { closePhenomenonPopover, ensureConnectedSpeechPreferences, fetchConnectedSpeech, renderConnectedSpeechLine } from "/static/js/shared/connected_speech.js";

const vid = decodeURIComponent(location.pathname.split("/").pop());
const video = $("#video");
const player = $("#player");
let data = null, cues = [], cur = -1, loop = false, autoPause = false;
let showTranslations = readPreference("zh");
let connectedSpeechOn = (() => { try { return localStorage.getItem("playerConnectedSpeech") === "1"; } catch { return false; } })();
const connectedSpeechOptions = () => ({ accent: readPreference("csAccent"), style: readPreference("csStyle"), display_mode: readPreference("csDisplay") });
const cueTranslations = new Map();
let pauseAt = null;
let stoppedCue = -1;
const lesson = $("#lesson");
let lessonIndex = -1, lessonRequest = 0;
let lessonNotes = new Map();
const lessonCache = new Map();

function noteFor(cue, key) { return cue?.notes?.[key]; }
function showsTranslation(i) { return cueTranslations.get(i) ?? showTranslations; }

function renderList() {
  $("#list").style.setProperty("--tm-w", `${Math.max(5, ...cues.map(c => fmtTime(c.start).length)) * 7 + 6}px`);
  $("#list").innerHTML = cues.map(c => `
    <div class="cue" data-i="${c.i}">
      <div class="tm">${fmtTime(c.start)}<span class="dscore"></span>${sentenceButton(c.text, c.i)}</div>
      <div><div class="en">${renderMarked(c.text, visibleMarks(c))}</div>${c.zh ? `<div class="zh"${showsTranslation(c.i) ? "" : " hidden"}${zhLowAttrs(c)}>${esc(c.zh)}</div>` : ""}</div>
    </div>`).join("");
}

function renderFocusList() {
  const entries = new Map();
  for (const cue of cues) {
    for (const { key } of visibleMarks(cue)) {
      const note = cue.notes?.[key];
      if (note && !entries.has(key)) entries.set(key, { note, cue });
    }
  }
  $("#focusCount").textContent = entries.size;
  $("#focusList").innerHTML = entries.size ? [...entries.values()].map(({ note, cue }) => `
    <article class="focus-entry">
      ${noteHtml(note, cue.i)}
      <button type="button" class="focus-source" data-focus-cue="${cue.i}">
        <span class="focus-time">${fmtTime(cue.start)}</span>
        <span>${esc(cue.text)}</span>
        <span aria-hidden="true">↗</span>
      </button>
    </article>`).join("") : '<p class="empty">这段视频暂无标注词句。</p>';
}

function followCurrent() {
  if ($("#list").hidden || !readPreference("follow")) return;
  $(".cue.active")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function showFocus(show) {
  $("#showTranscript").setAttribute("aria-pressed", !show);
  $("#showFocus").setAttribute("aria-pressed", show);
  $("#transcriptMeta").hidden = show;
  $("#list").hidden = show;
  $("#focusList").hidden = !show;
  if (!show) followCurrent();
}

function renderCaption() {
  const c = cues[cur], show = showsTranslation(cur);
  $("#cueBilingual").disabled = $("#cueEnglish").disabled = $("#cueConnectedSpeech").disabled = !c;
  $("#cueBilingual").setAttribute("aria-pressed", !!c && show);
  $("#cueEnglish").setAttribute("aria-pressed", !!c && !show);
  $("#cueConnectedSpeech").setAttribute("aria-pressed", String(connectedSpeechOn));
  if (!c) { $("#capEn").innerHTML = ""; $("#capZh").textContent = ""; $("#capZh").removeAttribute("data-low"); return; }
  closePhenomenonPopover();
  const caption = $("#capEn");
  const hasZh = !!(c.zh && c.zh.trim());
  if (connectedSpeechOn) {
    caption.classList.remove("interlinear");
    const markedHtml = renderMarked(c.text, visibleMarks(c));
    caption.innerHTML = markedHtml;
    $("#capZh").textContent = hasZh ? c.zh : "";
    $("#capZh").hidden = !show || !hasZh;
    $("#capZh").toggleAttribute("data-low", !!c.zhLow);
    $("#capZh").title = c.zhLow ? ZH_LOW : "";
    const requestIndex = cur;
    ensureConnectedSpeechPreferences().then(() => {
      if (!connectedSpeechOn || cur !== requestIndex || cues[cur] !== c) return;
      const options = connectedSpeechOptions();
      fetchConnectedSpeech([c.text], options).then(([result]) => {
        if (connectedSpeechOn && cur === requestIndex && cues[cur] === c) {
          caption.replaceChildren(renderConnectedSpeechLine(result, c, { sentenceId: "player", markedHtml, keyboardLookup: true }));
          spokenK = -1;
          spokenCue = -1;
          updateSpoken();
        }
      }).catch(error => {
        if (connectedSpeechOn && cur === requestIndex && cues[cur] === c) toast(error.message);
      });
      const upcoming = cues.slice(cur + 1, cur + 6).map(item => item.text);
      if (upcoming.length) fetchConnectedSpeech(upcoming, options).catch(() => {});
    });
    spokenK = -1;
    spokenCue = -1;
    updateSpoken();
    return;
  }
  const layered = glossOn && (show || (data.translator === "none" && !c.seg?.length)) && interlinearFor(c, data.translator);
  caption.classList.toggle("interlinear", layered);
  caption.innerHTML = layered ? renderInterlinear(c.text, visibleMarks(c), c.gl, c.seg) : renderMarked(c.text, visibleMarks(c));
  $("#capZh").textContent = layered || !hasZh ? "" : c.zh;
  $("#capZh").hidden = layered || !show || !hasZh;
  $("#capZh").toggleAttribute("data-low", !layered && !!c.zhLow);
  $("#capZh").title = !layered && c.zhLow ? ZH_LOW : "";
  spokenK = -1;
  spokenCue = -1;
  updateSpoken();
}

function setConnectedSpeech(enabled, notify = true) {
  connectedSpeechOn = Boolean(enabled);
  try { localStorage.setItem("playerConnectedSpeech", connectedSpeechOn ? "1" : "0"); } catch {}
  $("#cueConnectedSpeech").setAttribute("aria-pressed", String(connectedSpeechOn));
  renderCaption();
  if (notify) toast(connectedSpeechOn ? "连读标注：开" : "连读标注：关");
}

function setCurrent(i) {
  if (i === cur) return;
  cur = i;
  $$(".cue.active").forEach(el => el.classList.remove("active"));
  const c = cues[i];
  $("#analyze").disabled = !c || dict.on;
  renderCaption();
  if (!c) { $("#notes").innerHTML = ""; return; }
  $(`.cue[data-i="${i}"]`)?.classList.add("active");
  followCurrent();
  renderNotes();
  if (dict.on) dictReset();
}

function renderNotes() {
  const c = cues[cur];
  if (!c) return;
  const seen = new Set();
  const ns = visibleMarks(c).filter(m => !seen.has(m.key) && seen.add(m.key)).map(m => noteFor(c, m.key)).filter(Boolean);
  $("#notes").innerHTML = ns.map(n => noteHtml(n, c.i)).join("");
}

// ---------- highlight the word being spoken
// Whisper imports carry real word timings (cue.wt); otherwise estimate from the word's position in the line.
let karaoke = true, glossOn = true, spokenK = -1, spokenCue = -1;
function wordStarts(c) {
  if (c._ws) return c._ws;
  const matches = [...c.text.matchAll(WORD_RE)];
  if (Array.isArray(c.wt) && c.wt.length === matches.length) return (c._ws = c.wt.map(w => w[0]));
  if (Array.isArray(c.words) && c.words.length === matches.length) return (c._ws = c.words.map(w => w.start));
  const len = Math.max(1, c.text.length), dur = Math.max(0.1, c.end - c.start);
  return (c._ws = matches.map(m => c.start + dur * (m.index / len)));
}

function updateSpoken() {
  const c = cues[cur];
  let k = -1;
  if (c && karaoke && !dict.on) {
    const t = video.currentTime;
    if (t >= c.start - 0.05 && t <= c.end + 0.3) {
      const starts = wordStarts(c);
      while (k + 1 < starts.length && starts[k + 1] <= t + 0.03) k++;
    }
  }
  if (k === spokenK && cur === spokenCue) return;
  spokenK = k; spokenCue = cur;
  $$(".k-now, .ic-now").forEach(el => el.classList.remove("k-now", "ic-now"));
  if (k < 0) return;
  for (const root of [$("#capEn"), $(`.cue[data-i="${cur}"] .en`)]) {
    const el = root?.querySelector(`[data-k="${k}"]`);
    el?.classList.add("k-now");
    el?.closest(".ic")?.classList.add("ic-now");  // light up the phrase's Chinese too
  }
}

let spokenFrame = 0;
function spokenLoop() {
  checkBoundary();
  updateSpoken();
  spokenFrame = video.paused ? 0 : requestAnimationFrame(spokenLoop);
}
video.addEventListener("play", () => {
  if (stoppedCue >= 0) {
    const next = stoppedCue + 1;
    stoppedCue = -1;
    if (autoPause && next < cues.length) seekCue(next, false);
    pauseAt = autoPause && cues[cur] ? cues[cur].end : null;
  }
  if (!spokenFrame) spokenFrame = requestAnimationFrame(spokenLoop);
});
video.addEventListener("seeked", updateSpoken);

function indexAt(t) {
  // last cue that started at or before t
  let lo = 0, hi = cues.length - 1, ans = -1;
  while (lo <= hi) { const mid = (lo + hi) >> 1; if (cues[mid].start <= t + 0.05) { ans = mid; lo = mid + 1; } else hi = mid - 1; }
  return ans;
}

let ownSeek = false, pendingSearchSeek = null, playerReady = false;
function seekTime(time) {
  stoppedCue = -1;
  if (video.readyState >= 1) {
    pendingSearchSeek = null;
    ownSeek = true;
    video.currentTime = time;
  } else {
    if (pendingSearchSeek === null) video.addEventListener("loadedmetadata", () => {
      if (pendingSearchSeek === null) return;
      ownSeek = true;
      video.currentTime = pendingSearchSeek;
      pendingSearchSeek = null;
    }, { once: true });
    pendingSearchSeek = time;
  }
  setCurrent(indexAt(time));
  pauseAt = (autoPause || dict.on || lesson.open) && cues[cur] ? cues[cur].end : null;
}
window.addEventListener("echoloop:search-seek", event => {
  if (!playerReady || !Number.isFinite(event.detail) || event.detail < 0) return;
  seekTime(event.detail);
  event.preventDefault();
});
function seekCue(i, play = true) {
  if (!cues.length) return;
  i = Math.max(0, Math.min(cues.length - 1, i));
  stoppedCue = -1;
  ownSeek = true;
  video.currentTime = cues[i].start + 0.01;
  setCurrent(i);
  pauseAt = (autoPause || dict.on || lesson.open) ? cues[i].end : null;
  if (play) video.play();
}

function checkBoundary() {
  if (video.paused || video.seeking) return false;
  const t = video.currentTime;
  const c = cues[cur];
  // a frame can land after the cue ended: pause on the sentence that was actually played
  if (pauseAt !== null && t >= pauseAt) {
    stoppedCue = cur;
    video.pause();
    pauseAt = null;
    return true;
  }
  if (c && loop && t >= c.end - 0.05) { seekCue(cur, false); return true; }
  return false;
}

video.addEventListener("timeupdate", () => {
  if (video.seeking || checkBoundary() || stoppedCue >= 0 || dict.on || lesson.open) return;
  const t = video.currentTime;
  const i = indexAt(t);
  if (i !== cur) {
    setCurrent(i);
    if (autoPause && cues[i]) pauseAt = cues[i].end;
  }
});

// Dragging the progress bar during dictation moves to that sentence.
video.addEventListener("seeked", () => {
  if (ownSeek) { ownSeek = false; return; }
  if (dict.on) setCurrent(indexAt(video.currentTime));
});

// ---------- "最近在看": remember where playback is (sidebar link resumes there)
let lastProgressSave = 0;
function saveProgress(beacon = false) {
  if (!cues.length) return;
  lastProgressSave = Date.now();
  const body = JSON.stringify({ videoId: vid, time: video.currentTime || cues[Math.max(cur, 0)].start });
  if (beacon && navigator.sendBeacon) navigator.sendBeacon("/api/recent", new Blob([body], { type: "application/json" }));
  else fetch("/api/recent", { method: "POST", headers: { "content-type": "application/json" }, body }).catch(() => {});
}
video.addEventListener("timeupdate", () => { if (!video.paused && Date.now() - lastProgressSave > 15000) saveProgress(); });
video.addEventListener("pause", () => saveProgress());
window.addEventListener("pagehide", () => saveProgress(true));

// ---------- listening time for the daily plan: only while the video is actually playing
let listenSince = null, listenPending = 0;
function flushListen(leaving = false) {
  if (listenSince !== null) {
    listenPending += (Date.now() - listenSince) / 1000;
    listenSince = video.paused ? null : Date.now();
  }
  if (listenPending >= 5 || (leaving && listenPending >= 1)) {
    logStudyTime("listen", listenPending, leaving);
    listenPending = 0;
  }
}
video.addEventListener("play", () => { listenSince = Date.now(); });
video.addEventListener("pause", () => flushListen());
setInterval(() => { if (!video.paused) flushListen(); }, 30000);
window.addEventListener("pagehide", () => flushListen(true));

// ---------- word cards (shared code in common.js)
document.addEventListener("click", async e => {
  const sp = e.target.closest("[data-speak]");
  if (sp) { e.stopPropagation(); speak(sp.dataset.speak); return; }
  const sv = e.target.closest("[data-save]");
  if (sv) { e.stopPropagation(); return toggleSave(sv); }
  const ss = e.target.closest("[data-save-sent]");
  if (ss) {
    e.stopPropagation();
    const c = cues[+ss.dataset.saveSent];
    return toggleSentence(ss, { text: c.text, zh: c.zh, videoId: vid, time: c.start, end: c.end, title: data.title });
  }
  const word = e.target.closest(".w, mark");
  if (word) {
    e.stopPropagation();
    const row = word.closest(".cue");
    const ci = row ? +row.dataset.i : cur;
    if (row && ci !== cur) seekCue(ci, false);
    video.pause();
    return showWordCard(word, cues[ci]);
  }
  if (!e.target.closest(".pop")) hidePop();
  const source = e.target.closest("[data-focus-cue]");
  if (source) {
    video.pause();
    seekCue(Number(source.dataset.focusCue), false);
    $("#caption").scrollIntoView({ block: "nearest", behavior: "smooth" });
    return;
  }
  const row = e.target.closest(".cue");
  if (row) dict.on ? dictPlay(+row.dataset.i) : seekCue(+row.dataset.i);
});

function toggleSave(btn) {
  const c = cues[+btn.dataset.cue];
  return toggleSaved(btn, c, { videoId: vid, time: c.start }, lesson.contains(btn) ? lessonNotes.get(btn.dataset.save) : null)
    .catch(error => {
      if (lesson.contains(btn)) $("#lessonStatus").textContent = error.message;
      else toast(error.message);
    });
}

function lessonSection(title, rows, empty) {
  const content = rows.length ? `<ul class="lesson-list">${rows.join("")}</ul>` : `<p class="lesson-empty">${empty}</p>`;
  return `<section class="lesson-section"><h3>${title}</h3>${content}</section>`;
}

// The API speaks word/pos/meaning and phrase/explanation; the wordbook speaks en/zh with a type.
function lessonEntry(item, type) {
  const entry = type === "phrase"
    ? { en: item.phrase, zh: item.explanation, type }
    : { en: item.word, zh: item.meaning, type, pos: item.pos, phonetic: item.phonetic || "", tags: item.tags || [],
        lemma: item.lemma || item.word, lookup: true };
  lessonNotes.set(saveKey(entry), entry);
  return entry;
}

function readLessonEngine() {
  try {
    const v = localStorage.getItem("lessonEngine");
    return v === "local" || v === "api" ? v : null;
  } catch { return null; }
}
function saveLessonEngine(v) {
  try { localStorage.setItem("lessonEngine", v); } catch {}
}

function lessonFootHtml(statusHtml, selectedEngine) {
  const value = selectedEngine || "local";
  return `<div class="lesson-foot">${statusHtml}<div class="lesson-actions"><select class="lesson-engine" id="lessonEngine" aria-label="解析方式"><option value="local"${value === "local" ? " selected" : ""}>本地解析</option><option value="api"${value === "api" ? " selected" : ""}>AI 精讲</option></select><button type="button" class="lesson-refresh" id="lessonRefresh">重新解析</button></div></div>`;
}

function bindLessonFoot() {
  const sel = $("#lessonEngine");
  if (sel) sel.onchange = () => {
    saveLessonEngine(sel.value);
    loadLesson(false);
  };
  const btn = $("#lessonRefresh");
  if (btn) btn.onclick = () => loadLesson(true);
}

function renderLesson(result, { fromMemory = false } = {}) {
  const index = lessonIndex, cue = cues[index];
  if (!cue) return;
  lessonNotes.clear();
  $("#lessonText").textContent = result.sentence || cue.text;
  $("#lessonZh").textContent = result.translation || cue.zh || "";
  $("#lessonZh").hidden = !$("#lessonZh").textContent;
  const structure = (result.structure || []).map(s =>
    `<li><b lang="en">${esc(s.segment)}</b>：<span>${esc(s.role)}</span></li>`);
  const vocabulary = (result.vocabulary || []).map(v => {
    const key = saveKey(lessonEntry(v, "word"));
    const pos = posTagHtml(v.pos);
    return `<li><button type="button" class="word-link" data-lesson-word="${esc(key)}" title="查看释义与收藏">${esc(v.word)}</button>：${pos}<span>${esc(v.meaning)}</span></li>`;
  });
  const expressions = (result.expressions || []).map(e => {
    const entry = lessonEntry(e, "phrase");
    const on = savedWords.has(e.phrase.toLowerCase());
    return `<li><b lang="en">${esc(e.phrase)}</b>：<span>${esc(e.explanation)}</span><button type="button"
      class="lesson-save ${on ? "saved" : ""}" data-save="${esc(saveKey(entry))}" data-cue="${index}"
      data-title="收藏短语" data-title-on="取消收藏短语"
      title="${on ? "取消收藏短语" : "收藏短语"}" aria-label="${on ? "取消收藏短语" : "收藏短语"}" aria-pressed="${on}">${starSvg(on)}</button></li>`;
  });
  const body = lessonSection("句子结构", structure, "未识别到可拆解的成分。")
    + lessonSection("重点词语", vocabulary, "本句没有需要重点掌握的词汇。")
    + lessonSection("重点搭配", expressions, "本句没有需要积累的搭配。");
  const cached = fromMemory || result.cached;
  const status = cached
    ? (result.source === "local" ? "已缓存 · 本地句法与词典释义" : "已缓存 · 模型解析")
    : (result.source === "local" ? "本地句法与词典释义" : "模型解析 · 考试标签来自词典");
  const selectedEngine = readLessonEngine() || (result.source === "api" ? "api" : "local");
  $("#lessonCards").innerHTML = body + lessonFootHtml(`<span class="lesson-status" id="lessonStatus" role="status">${status}</span>`, selectedEngine);
  bindLessonFoot();
}

async function loadLesson(force = false) {
  const request = ++lessonRequest;
  const index = lessonIndex, cue = cues[index];
  if (!cue) return;
  const engine = readLessonEngine();
  const cacheKey = `${index}:${engine || "auto"}:${profileTrack()}:${cue.text}`;
  const cards = $("#lessonCards");
  if (!force && lessonCache.has(cacheKey)) {
    cards.removeAttribute("aria-busy");
    renderLesson(lessonCache.get(cacheKey), { fromMemory: true });
    return;
  }
  hidePop();
  const refreshBtn = $("#lessonRefresh");
  if (refreshBtn) refreshBtn.disabled = true;
  const engineSelect = $("#lessonEngine");
  if (engineSelect) engineSelect.disabled = true;
  cards.setAttribute("aria-busy", "true");
  cards.innerHTML = '<div class="lesson-skeleton" role="status" aria-label="正在解析本句"><i></i><i></i><i></i></div>';
  try {
    const body = { videoId: vid, index, text: cue.text };
    if (force) body.force = true;
    if (engine) body.engine = engine;
    const result = await api("/api/sentence/analyze", { method: "POST", body });
    if (request !== lessonRequest) return;
    const sourceEngine = result.source === "api" ? "api" : "local";
    lessonCache.set(cacheKey, result);
    lessonCache.set(`${index}:${sourceEngine}:${profileTrack()}:${cue.text}`, result);
    renderLesson(result);
  } catch (error) {
    if (request !== lessonRequest) return;
    cards.innerHTML = `<p class="lesson-error" role="alert">${esc(error.message)}</p><button class="btn" id="lessonRetry">重新解析</button>`
      + lessonFootHtml('<span class="lesson-status" id="lessonStatus" role="status"></span>', engine);
    $("#lessonRetry").onclick = () => loadLesson(force);
    bindLessonFoot();
  } finally {
    if (request === lessonRequest) cards.removeAttribute("aria-busy");
  }
}

$("#analyze").onclick = () => {
  if (!cues[cur] || dict.on) return;
  video.pause();
  hidePop();
  lessonIndex = cur;
  lessonNotes.clear();
  $("#lessonText").textContent = cues[cur].text;
  $("#lessonZh").textContent = cues[cur].zh || "";
  $("#lessonZh").hidden = !$("#lessonZh").textContent;
  // the lookup card lives outside the dialog and would render behind its backdrop
  lesson.append($("#pop"));
  lesson.showModal();
  $(".lesson-scroll").scrollTop = 0;
  loadLesson();
};
$("#lessonReplay").onclick = () => {
  seekCue(lessonIndex, false);
  pauseAt = cues[lessonIndex].end;
  video.play().catch(() => toast("无法播放本句"));
};
$("#lessonClose").onclick = () => lesson.close();
lesson.addEventListener("click", event => {
  if (event.target === lesson) return lesson.close();
  const word = event.target.closest("[data-lesson-word]");
  if (!word) return;
  event.stopPropagation();
  const entry = lessonNotes.get(word.dataset.lessonWord);
  if (entry) showPop(word, noteHtml(entry, lessonIndex, { bare: true }));
});
lesson.addEventListener("cancel", event => {
  event.preventDefault();
  if ($("#pop")?.classList.contains("show")) hidePop();
  else lesson.close();
});
lesson.addEventListener("close", () => {
  lessonIndex = -1;
  video.pause();
  hidePop();
  document.body.insertBefore($("#pop"), lesson);
  setAutoPause(autoPause);
});

// ---------- dictation (听写)
const dict = { on: false, checked: false, records: {}, revealed: new Set() };
function renderGrade(result) {
  $("#dictResult").innerHTML = gradeHtml(result, "Enter 下一句");
}

function isWrong(i) { return dict.records[i] && dict.records[i].score < DICT_PASS; }

function markRow(i) {
  const row = $(`.cue[data-i="${i}"]`);
  if (!row) return;
  const r = dict.records[i];
  row.classList.toggle("dict-done", Boolean(r) || dict.revealed.has(i));
  const chip = row.querySelector(".dscore");
  chip.textContent = r ? Math.round(r.score * 100) + "%" : "";
  chip.className = "dscore" + (r ? (r.score >= DICT_PASS ? " good" : " bad") : "");
}

function dictStats() {
  const recs = Object.values(dict.records);
  if (!recs.length) { $("#dictProgress").textContent = `共 ${cues.length} 句`; return; }
  const avg = recs.reduce((sum, r) => sum + r.score, 0) / recs.length;
  const wrong = Object.keys(dict.records).filter(isWrong).length;
  $("#dictProgress").textContent = `已听写 ${recs.length}/${cues.length} 句 · 平均 ${Math.round(avg * 100)}% · 待重练 ${wrong} 句`;
}

function dictReset() {
  dict.checked = false;
  player.classList.remove("revealed");
  $("#dictInput").value = "";
  const r = dict.records[cur];
  $("#dictResult").innerHTML = r ? `<p class="dict-prev">上次 ${Math.round(r.score * 100)}%，已练 ${r.tries} 次</p>` : "";
  if (document.activeElement !== $("#dictInput")) $("#dictInput").focus({ preventScroll: true });
}

function dictPlay(i = cur, rate = null) {
  if (!cues.length) return;
  seekCue(Math.max(0, i), false);
  pauseAt = cues[cur].end;
  video.playbackRate = rate || Number(readPreference("speed"));
  video.play().catch(() => toast("按空格或 ↑ 开始播放这句"));
  $("#dictInput").focus({ preventScroll: true });
}

function dictNext(step = 1) {
  let i = cur + step;
  if ($("#dictWrongOnly").checked) while (i >= 0 && i < cues.length && !isWrong(i)) i += step;
  if (i < 0 || i >= cues.length) {
    toast($("#dictWrongOnly").checked ? "这个方向没有错句了" : step > 0 ? "已经是最后一句" : "已经是第一句");
    return;
  }
  dictPlay(i);
}

function reveal() {
  dict.revealed.add(cur);
  player.classList.add("revealed");
  markRow(cur);
}

async function dictCheck() {
  const c = cues[cur];
  if (!c) return;
  if (dict.checked) return dictNext(1);
  const typed = $("#dictInput").value.trim();
  if (!typed) { toast("先写下听到的内容，按 ↑ 可以重听"); return; }
  const result = gradeDictation(c.text, typed);
  dict.checked = true;
  renderGrade(result);
  reveal();
  try {
    dict.records[cur] = await api(`/api/dictation/${encodeURIComponent(vid)}`, { method: "POST", body: { i: cur, score: result.score, typed } });
  } catch { toast("成绩没有保存成功"); }
  markRow(cur);
  dictStats();
  refreshSidebar();
}

function setDictation(on) {
  dict.on = on;
  $("#analyze").disabled = on || !cues[cur];
  player.classList.toggle("dictating", on);
  $("#dictBtn").classList.toggle("on", on);
  $("#dictBtn").setAttribute("aria-pressed", on);
  $("#dict").hidden = !on;
  if (on) {
    showFocus(false);
    dictStats();
    dictReset();
    dictPlay(Math.max(cur, 0));
  } else {
    player.classList.remove("revealed");
    video.playbackRate = Number(readPreference("speed"));
    pauseAt = autoPause && cues[cur] ? cues[cur].end : null;
  }
}

$("#dictBtn").onclick = () => setDictation(!dict.on);
$("#dictForm").onsubmit = event => { event.preventDefault(); dictCheck(); };
$("#dictInput").addEventListener("keydown", event => {
  if (event.key === "ArrowUp") { event.preventDefault(); dictPlay(cur); }
});
$("#dictReplay").onclick = () => dictPlay(cur);
$("#dictSlow").onclick = () => dictPlay(cur, 0.75);
$("#dictHint").onclick = () => {
  const c = cues[cur];
  if (!c || dict.checked) return;
  const hint = dictTokens(c.text).map(w => w[0] + "_".repeat(w.length - 1)).join(" ");
  $("#dictResult").innerHTML = `<p class="dict-hint">${esc(hint)}</p>`;
  $("#dictInput").focus();
};
$("#dictReveal").onclick = () => {
  if (!cues[cur]) return;
  dict.checked = true;
  reveal();
  $("#dictResult").innerHTML = `<p class="dict-prev">${esc(cues[cur].text)}</p><p class="dict-prev">这句没有记成绩。Enter 下一句</p>`;
  $("#dictInput").focus();
};
$("#dictWrongOnly").onchange = event => {
  if (!event.target.checked) return;
  if (!Object.keys(dict.records).some(isWrong)) { event.target.checked = false; toast("还没有错句，先听写几句"); return; }
  if (!isWrong(cur)) dictPlay(cues.findIndex((_, i) => isWrong(i)));
};

function renderCueMeta() {
  const aligned = cues.some(c => c.seg && c.seg.length);
  const trText = data.translation_status === "none"
    ? "未翻译"
    : translationLabel(data.translator, data.translatorModel, aligned);
  $("#cueCount").textContent = [`${cues.length} 句字幕`, `英文：${data.subtitleSource === "whisper" ? "本机识别" : "平台字幕"}`,
    `${translationName(data.lang)}：${trText}`].join(" · ");
}

function renderTranslationNotice() {
  const el = $("#translationNotice");
  const st = data?.translation_status;
  const hasMissing = data?.lang !== "en" && (st === "none" || st === "partial_none" || cues.some(c => !(c.zh || "").trim()));
  if (!hasMissing) { el.hidden = true; return; }
  const reason = data.translation_fallback_reason ? `（${data.translation_fallback_reason}）` : "";
  const msg = st === "none" || cues.every(c => !(c.zh || "").trim())
    ? `当前仅导入了英文字幕${reason}。`
    : `部分字幕尚未翻译${reason}。`;
  el.innerHTML = `<span>${esc(msg)}</span><div class="translation-notice-actions"><button type="button" class="btn" id="noticeRetranslate">重新翻译</button><a class="btn ghost" href="/settings/services#translation">翻译设置</a></div>`;
  $("#noticeRetranslate", el).onclick = retranslate;
  el.hidden = false;
}

// ---------- 重新翻译: translate this video again with the API model or local engine
async function retranslate() {
  const btn = $("#retranslate");
  if (!(await confirmRetranslate(cues.length, "这个视频"))) return;
  btn.disabled = true;
  try {
    const job = await api(`/api/video/${encodeURIComponent(vid)}/retranslate`, { method: "POST" });
    await waitForJob(job.id, { onUpdate: current => {
      btn.textContent = current.stage === "queued" ? "排队中…" : `翻译中 ${Math.round(current.percent)}%`;
    } });
    data = await api(`/api/video/${encodeURIComponent(vid)}`);
    cues = data.cues;
    lessonCache.clear();
    renderCueMeta();
    rerenderMarks();
    showLanguageNotice($("#langNotice"), data.lang, "这个视频", retranslate);  // hides once the languages match
    renderTranslationNotice();
    toast("已重新翻译");
  } catch (e) {
    alertDialog(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "重新翻译";
  }
}
$("#retranslate").onclick = retranslate;

// ---------- controls
function setAutoPause(enabled) {
  autoPause = enabled;
  player.classList.toggle("intensive", enabled);
  pauseAt = autoPause && cues[cur] ? cues[cur].end : null;
}

function selectAutoPause(intensive) {
  if (dict.on) setDictation(false);
  loop = false;
  setAutoPause(intensive);
  try { localStorage.setItem("autoPause", intensive ? "1" : "0"); } catch {}
}

function setSubtitleMode(show, currentOnly = false) {
  if (currentOnly) {
    if (!cues[cur]) return;
    if (show === showTranslations) cueTranslations.delete(cur);
    else cueTranslations.set(cur, show);
    const translation = $(`.cue[data-i="${cur}"] .zh`);
    if (translation) translation.hidden = !show;
  } else {
    showTranslations = show;
    cueTranslations.clear();
    $$("#list .cue .zh").forEach(translation => { translation.hidden = !show; });
  }
  $("#modeBilingual").setAttribute("aria-pressed", showTranslations);
  $("#modeEnglish").setAttribute("aria-pressed", !showTranslations);
  renderCaption();
}
$("#modeBilingual").onclick = () => setSubtitleMode(true);
$("#modeEnglish").onclick = () => setSubtitleMode(false);
$("#cueBilingual").onclick = () => setSubtitleMode(true, true);
$("#cueEnglish").onclick = () => setSubtitleMode(false, true);
$("#cueConnectedSpeech").onclick = () => setConnectedSpeech(!connectedSpeechOn);

function applyPlaybackPreferences() {
  const rate = Number(readPreference("speed"));
  video.defaultPlaybackRate = rate;
  video.playbackRate = rate;
  loop = readPreference("loop");
  setAutoPause(readPreference("autoPause"));
  setSubtitleMode(readPreference("zh"));
  player.classList.toggle("no-marks", !readPreference("marks"));
  karaoke = readPreference("karaoke");
  const gloss = readPreference("gloss");
  if (gloss !== glossOn) { glossOn = gloss; if (cues[cur]) { const i = cur; cur = -1; setCurrent(i); } }
}

$("#showTranscript").onclick = () => showFocus(false);
$("#showFocus").onclick = () => showFocus(true);
$("#prev").onclick = () => dict.on ? dictNext(-1) : seekCue(cur - 1);
$("#next").onclick = () => dict.on ? dictNext(1) : seekCue(cur + 1);
$("#replay").onclick = () => dict.on ? dictPlay(cur) : seekCue(Math.max(cur, 0));
$("#export").onchange = e => { if (e.target.value) location.href = `/api/export/${encodeURIComponent(vid)}.srt?mode=${e.target.value}`; e.target.value = ""; };

function rerenderMarks() {
  if (!cues.length) return;
  renderList();
  renderFocusList();
  cues.forEach((_, i) => markRow(i));
  const i = cur; cur = -1; setCurrent(i);
}
// level, target or 我认识 changed (here or in another tab): mark again
window.addEventListener("profilechange", () => { lessonCache.clear(); if (cues.length) rerenderMarks(); });

window.addEventListener("pageshow", event => {
  if (event.persisted && player.isConnected) {
    applyPlaybackPreferences();
    rerenderMarks();
    followCurrent();
  }
});

document.addEventListener("keydown", e => {
  if (document.querySelector("dialog[open]") || e.defaultPrevented || e.target.closest?.("input, select, textarea") || e.metaKey || e.ctrlKey) return;
  const k = e.key.toLowerCase();
  if (k === " " && e.target.closest("button, a")) return;
  if (k === " " && dict.on) { e.preventDefault(); video.paused ? dictPlay(cur) : video.pause(); }
  else if (k === " ") { e.preventDefault(); video.paused ? (pauseAt = autoPause && cues[cur] ? cues[cur].end : null, video.play()) : video.pause(); }
  else if (k === "arrowleft") { e.preventDefault(); dict.on ? dictNext(-1) : seekCue(cur - 1); }
  else if (k === "arrowright") { e.preventDefault(); dict.on ? dictNext(1) : seekCue(cur + 1); }
  else if (k === "arrowup") { e.preventDefault(); dict.on ? dictPlay(cur) : seekCue(Math.max(cur, 0)); }
  else if (k === "d") { e.preventDefault(); setDictation(!dict.on); }
  else if (k === "l") { loop = !loop; if (loop) setAutoPause(false); toast(loop ? "单句循环：开" : "单句循环：关"); }
  else if (k === "p") { selectAutoPause(!autoPause); toast(autoPause ? "逐句暂停：开" : "逐句暂停：关"); }
  else if (k === "c") setSubtitleMode(!showTranslations);
  else if (k === "m") player.classList.toggle("no-marks");
  else if (k === "g") { glossOn = !glossOn; const i = cur; cur = -1; setCurrent(i); toast(glossOn ? "逐词释义：开" : "逐词释义：关"); }
  else if (k === "v") { e.preventDefault(); setConnectedSpeech(!connectedSpeechOn); }
  else if (k === "escape") { hidePop(); closePhenomenonPopover(); }
});

function showSourceInfo(data) {
  const lines = [];
  if (data.uploader) lines.push(`来源：${data.uploader}`);
  if (data.url) lines.push(`原始链接：${data.url}`);
  if (data.duration) lines.push(`时长：${fmtTime(data.duration)}`);
  if (data.subtitleSource === "whisper") lines.push("字幕来源：本机转写");
  if (data.subtitleSource === "subtitles") lines.push("字幕来源：平台字幕");
  showDialog("视频来源信息", { detail: lines.join("\n") || "这个视频没有可显示的来源信息。", ok: "关闭", alert: true });
}

(async () => {
  try {
    data = await api(`/api/video/${encodeURIComponent(vid)}`);
  } catch { document.body.innerHTML = `<div class="wrap"><p>找不到这个视频。<a href="/listening">返回资料库</a></p></div>`; return; }
  cues = data.cues;
  document.title = `${data.title} · 播放器`;
  $("#title").textContent = data.title;
  $("#title").title = data.title;
  $("#sourceInfoBtn").onclick = () => showSourceInfo(data);
  if (data.preview) {
    const note = document.createElement("p");
    note.className = "preview-note player-preview";
    note.textContent = `只下载到试看片段（完整 ${fmtTime(data.preview.full)}）：这个视频要登录会员才能看全。`;
    $(".player-title-row").after(note);
  }
  await loadLanguage();  // language names for the labels below
  renderCueMeta();
  showLanguageNotice($("#langNotice"), data.lang, "这个视频", retranslate);
  renderTranslationNotice();
  video.src = `/media/${encodeURIComponent(vid)}/${encodeURIComponent(data.video)}`;
  if (data.poster) video.poster = data.poster;  // shown before playing, and all the time for audio-only videos
  await loadSavedWords();
  dict.records = await api(`/api/dictation/${encodeURIComponent(vid)}`).catch(() => ({}));
  $("#dictSourceNote").hidden = data.subtitleSource !== "whisper";
  renderList();
  renderFocusList();
  cues.forEach((_, i) => markRow(i));
  playerReady = true;
  const t = parseFloat(new URLSearchParams(location.search).get("t"));
  if (Number.isFinite(t) && t >= 0) seekTime(t);
  else setCurrent(0);
  applyPlaybackPreferences();
  saveProgress();
  const dictate = new URLSearchParams(location.search).get("dictate");
  if (dictate === "wrong" && Object.keys(dict.records).some(isWrong)) {
    $("#dictWrongOnly").checked = true;
    if (!isWrong(cur)) setCurrent(cues.findIndex((_, i) => isWrong(i)));
  }
  if (dictate) setDictation(true);
})();
