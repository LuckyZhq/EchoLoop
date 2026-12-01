let items = [];
let sourceFilter = "all";
let searchQuery = "";
let practiceMode = false;
const practiceState = new Map(); // id -> { typed, result, showHint }

const clipAudio = new Audio();
let clipEnd = null;
clipAudio.addEventListener("timeupdate", () => {
  if (clipEnd !== null && clipAudio.currentTime >= clipEnd) {
    clipAudio.pause();
    clipEnd = null;
  }
});

const lesson = $("#lesson");
let activeLessonId = null;
let activePopSentence = null;
let lessonRequest = 0;
let lessonNotes = new Map();
const lessonCache = new Map();

const ANALYZE_ICON = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M4 12h10M4 17h7"/><circle cx="17.5" cy="15.5" r="2.5"/><path d="m19.5 17.5 2 2"/></svg>';

function playClip(s) {
  if (!s) return;
  if (!s.media) return speak(s.text, 0.95);
  const go = () => {
    clipAudio.currentTime = s.time || 0;
    clipEnd = s.end ?? null;
    clipAudio.play().catch(() => {});
  };
  if (!clipAudio.src.endsWith(s.media)) {
    clipAudio.src = s.media;
    clipAudio.addEventListener("loadedmetadata", go, { once: true });
    clipAudio.load();
  } else {
    go();
  }
}

function firstLetterHint(text) {
  return String(text || "").replace(/[A-Za-z][A-Za-z'’-]*/g, w => w[0] + "_".repeat(Math.max(1, w.length - 1)));
}

function formatWrappedTitle(raw) {
  const t = String(raw || "").trim();
  if (!t) return "";
  return t.startsWith("《") ? esc(t) : `《${esc(t)}》`;
}

function sentenceSourceText(s) {
  const title = (s.sourceTitle || s.title || "").trim();
  const wrapped = title ? (title.startsWith("《") ? title : `《${title}》`) : "";
  if (s.videoId) {
    if (s.videoGone) return "视频（已删除）";
    const timeStr = Number.isFinite(Number(s.time)) ? ` ${fmtTime(s.time)}` : "";
    return `视频 · ${wrapped || "原视频"}${timeStr}`;
  }
  if (s.articleId) {
    if (s.articleGone) return "文章（已删除）";
    return `文章 · ${wrapped || "原文章"}`;
  }
  return wrapped;
}

function sourceHtml(s) {
  const title = (s.sourceTitle || s.title || "").trim();
  const wrapped = formatWrappedTitle(title);
  if (s.videoId) {
    if (s.videoGone) return `<span class="sentence-source">视频（已删除）</span>`;
    const timeStr = Number.isFinite(Number(s.time)) ? ` ${fmtTime(s.time)}` : "";
    const href = `/player/${encodeURIComponent(s.videoId)}?t=${s.time || 0}`;
    return `<span class="sentence-source">视频 · <a class="source-jump" href="${href}">${wrapped || "原视频"}${timeStr} ↗</a></span>`;
  }
  if (s.articleId) {
    if (s.articleGone) return `<span class="sentence-source">文章（已删除）</span>`;
    const href = `/reading/${encodeURIComponent(s.articleId)}#s${s.sentenceIndex || 0}`;
    return `<span class="sentence-source">文章 · <a class="source-jump" href="${href}">${wrapped || "原文章"} ↗</a></span>`;
  }
  return wrapped ? `<span class="sentence-source">${wrapped}</span>` : `<span class="sentence-source"></span>`;
}

function filteredItems() {
  const q = searchQuery.trim().toLowerCase();
  return items.filter(s => {
    if (sourceFilter === "video" && !s.videoId) return false;
    if (sourceFilter === "article" && !s.articleId) return false;
    if (!q) return true;
    const title = (s.sourceTitle || s.title || "").toLowerCase();
    return (s.text || "").toLowerCase().includes(q)
      || (s.zh || "").toLowerCase().includes(q)
      || title.includes(q);
  });
}

function renderPracticeGrade(s, st) {
  if (!st?.result) return "";
  const pct = Math.round((st.result.score || 0) * 100);
  const cls = pct >= 85 ? "good-text" : pct >= 60 ? "" : "bad-text";
  return `<div class="sentence-grade">
    <div class="dict-score"><strong class="${cls}">得分 ${pct}%</strong></div>
    <div class="dict-grade">${gradeHtml(st.result)}</div>
    <div class="saved-sentence">${esc(s.text)}</div>
  </div>`;
}

function sentenceCardHtml(s) {
  const hasLiveVideo = Boolean(s.videoId && !s.videoGone);
  const hasLiveArticle = Boolean(s.articleId && !s.articleGone);
  return `
    <article class="vitem sentence-card" data-sid="${esc(s.id)}">
      <div class="sentence-main">
        <div class="saved-sentence sentence-en" lang="en">${renderMarked(s.text, [])}</div>
        ${s.zh ? `<div class="sentence-zh">${esc(s.zh)}</div>` : ""}
      </div>
      <div class="sentence-foot">
        ${sourceHtml(s)}
        <div class="ops sentence-ops">
          <button type="button" class="iconbtn" data-play="${esc(s.id)}" title="${s.media ? "播放原声" : "朗读"}" aria-label="${s.media ? "播放原声" : "朗读"}">${s.media ? `${iconSvg("headphones")} 原声` : `${iconSvg("speak")} 朗读`}</button>
          <button type="button" class="iconbtn" data-analyze="${esc(s.id)}" aria-haspopup="dialog" aria-controls="lesson" title="句子解析">${ANALYZE_ICON} 解析</button>
          ${hasLiveVideo ? `<a class="iconbtn" href="/player/${encodeURIComponent(s.videoId)}?t=${s.time || 0}">${iconSvg("play")} 跳转视频</a>` : ""}
          ${hasLiveArticle ? `<a class="iconbtn" href="/reading/${encodeURIComponent(s.articleId)}#s${s.sentenceIndex || 0}">${iconSvg("article")} 跳转原文</a>` : ""}
          <button type="button" class="iconbtn" data-copy="${esc(s.id)}" title="复制英文与译文">复制</button>
          <button type="button" class="iconbtn" data-del="${esc(s.id)}">删除</button>
        </div>
      </div>
    </article>`;
}

function practiceCardHtml(s) {
  const st = practiceState.get(s.id) || {};
  return `
    <article class="vitem sentence-card" data-sid="${esc(s.id)}">
      <div class="sentence-main">
        <div class="saved-sentence">${esc(s.zh || "（该句暂无中文译文，可点击朗读听原声）")}</div>
        ${st.showHint ? `<div class="sentence-hint">${esc(firstLetterHint(s.text))}</div>` : ""}
        <div class="sentence-practice">
          <input type="text" class="dict-input" data-practice-input="${esc(s.id)}" value="${esc(st.typed || "")}" placeholder="根据中文意思输入英文，按 Enter 提交" autocomplete="off" spellcheck="false">
          <button type="button" class="btn primary small" data-practice-check="${esc(s.id)}">核对</button>
        </div>
        ${renderPracticeGrade(s, st)}
      </div>
      <div class="sentence-foot">
        ${sourceHtml(s)}
        <div class="ops sentence-ops">
          <button type="button" class="iconbtn" data-play="${esc(s.id)}" title="${s.media ? "播放原声" : "朗读"}" aria-label="${s.media ? "播放原声" : "朗读"}">${s.media ? `${iconSvg("headphones")} 播放原声` : `${iconSvg("speak")} 朗读`}</button>
          <button type="button" class="iconbtn${st.showHint ? " saved" : ""}" data-hint="${esc(s.id)}">${st.showHint ? "隐藏提示" : "显示提示（首字母）"}</button>
        </div>
      </div>
    </article>`;
}

function render() {
  const shown = filteredItems();
  $("#count").textContent = !items.length
    ? ""
    : shown.length === items.length
      ? `${items.length} 句`
      : `${shown.length} / ${items.length} 句`;
  $("#practiceToggle").hidden = !items.length;
  $("#practiceToggle").classList.toggle("on", practiceMode);
  $("#practiceToggle").setAttribute("aria-pressed", String(practiceMode));
  $("#practiceToggle").textContent = practiceMode ? "退出练习" : "练习模式";
  $("#exportMdBtn").hidden = !shown.length;

  if (!items.length) {
    $("#list").innerHTML = `<div class="empty">还没有金句摘录。在播放器右侧的逐句原文里，或文章里每句后面，点星标即可收入「金句摘录」。</div>`;
    return;
  }
  if (!shown.length) {
    $("#list").innerHTML = `<div class="empty">没有找到符合当前筛选或搜索条件的金句。</div>`;
    return;
  }
  $("#list").innerHTML = shown.map(s => (practiceMode ? practiceCardHtml(s) : sentenceCardHtml(s))).join("");
}

function checkSentence(id) {
  const s = items.find(x => x.id === id);
  const input = document.querySelector(`[data-practice-input="${CSS.escape(id)}"]`);
  if (!s || !input) return;
  const typed = input.value.trim();
  if (!typed) {
    toast("先输入你的英文回译");
    input.focus();
    return;
  }
  const prev = practiceState.get(id) || {};
  practiceState.set(id, { ...prev, typed, result: gradeDictation(s.text, typed) });
  render();
}

async function copySentence(s) {
  const text = s.zh ? `${s.text}\n${s.zh}` : s.text;
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制");
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.cssText = "position:fixed;opacity:0";
    document.body.append(ta);
    ta.select();
    try {
      document.execCommand("copy");
      toast("已复制");
    } catch {
      toast("复制失败，请手动复制");
    } finally {
      ta.remove();
    }
  }
}

function exportMarkdown() {
  const shown = filteredItems();
  if (!shown.length) return;
  const lines = ["# 金句摘录", ""];
  for (const s of shown) {
    lines.push(`- **${s.text}**`);
    if (s.zh) lines.push(`  ${s.zh}`);
    const src = sentenceSourceText(s);
    if (src) lines.push(`  *来源：${src}*`);
    lines.push("");
  }
  const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/markdown;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "金句摘录.md";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---------- sentence lesson dialog (#lesson)
function lessonSection(title, rows, empty) {
  const content = rows.length ? `<ul class="lesson-list">${rows.join("")}</ul>` : `<p class="lesson-empty">${empty}</p>`;
  return `<section class="lesson-section"><h3>${title}</h3>${content}</section>`;
}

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

function renderLesson(result, s, { fromMemory = false } = {}) {
  lessonNotes.clear();
  $("#lessonText").textContent = result.sentence || s.text;
  $("#lessonZh").textContent = result.translation || s.zh || "";
  $("#lessonZh").hidden = !$("#lessonZh").textContent;
  const cueIdx = s.sentenceIndex || 0;
  const structure = (result.structure || []).map(item =>
    `<li><b lang="en">${esc(item.segment)}</b>：<span>${esc(item.role)}</span></li>`);
  const vocabulary = (result.vocabulary || []).map(item => {
    const key = saveKey(lessonEntry(item, "word"));
    const pos = posTagHtml(item.pos);
    return `<li><button type="button" class="word-link" data-lesson-word="${esc(key)}" title="查看释义与收藏">${esc(item.word)}</button>：${pos}<span>${esc(item.meaning)}</span></li>`;
  });
  const expressions = (result.expressions || []).map(item => {
    const entry = lessonEntry(item, "phrase");
    const on = savedWords.has(item.phrase.toLowerCase());
    return `<li><b lang="en">${esc(item.phrase)}</b>：<span>${esc(item.explanation)}</span><button type="button"
      class="lesson-save ${on ? "saved" : ""}" data-save="${esc(saveKey(entry))}" data-cue="${cueIdx}"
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
  const s = items.find(x => x.id === activeLessonId);
  if (!s) return;
  const engine = readLessonEngine();
  const cacheKey = `${s.id}:${engine || "auto"}:${profileTrack()}:${s.text}`;
  const cards = $("#lessonCards");
  if (!force && lessonCache.has(cacheKey)) {
    cards.removeAttribute("aria-busy");
    renderLesson(lessonCache.get(cacheKey), s, { fromMemory: true });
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
    const body = { sentenceId: s.id };
    if (force) body.force = true;
    if (engine) body.engine = engine;
    const result = await api("/api/sentence/analyze", { method: "POST", body });
    if (request !== lessonRequest) return;
    const sourceEngine = result.source === "api" ? "api" : "local";
    lessonCache.set(cacheKey, result);
    lessonCache.set(`${s.id}:${sourceEngine}:${profileTrack()}:${s.text}`, result);
    renderLesson(result, s);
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

function openLesson(s) {
  hidePop();
  activeLessonId = s.id;
  lessonNotes.clear();
  $("#lessonText").textContent = s.text;
  $("#lessonZh").textContent = s.zh || "";
  $("#lessonZh").hidden = !s.zh;
  lesson.append($("#pop"));
  lesson.showModal();
  $(".lesson-scroll").scrollTop = 0;
  loadLesson(false);
}

function sentenceCueAndSource(s) {
  const cue = { i: s.sentenceIndex || 0, text: s.text, zh: s.zh || "", marks: [], notes: {} };
  const source = s.videoId
    ? { videoId: s.videoId, time: s.time || 0 }
    : s.articleId
      ? { articleId: s.articleId, sentenceIndex: s.sentenceIndex || 0 }
      : {};
  return { cue, source };
}

// ---------- events
$("#sourceTabs").addEventListener("click", e => {
  const btn = e.target.closest("[data-source]");
  if (!btn) return;
  sourceFilter = btn.dataset.source;
  for (const b of $$("#sourceTabs [data-source]")) {
    const on = b === btn;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", String(on));
  }
  hidePop();
  render();
});

$("#searchInput").addEventListener("input", e => {
  searchQuery = e.target.value;
  hidePop();
  render();
});

$("#practiceToggle").addEventListener("click", () => {
  practiceMode = !practiceMode;
  hidePop();
  render();
});

$("#exportMdBtn").addEventListener("click", exportMarkdown);

$("#lessonReplay").addEventListener("click", () => {
  const s = items.find(x => x.id === activeLessonId);
  if (s) playClip(s);
});
$("#lessonClose").addEventListener("click", () => lesson.close());
lesson.addEventListener("click", event => {
  if (event.target === lesson) return lesson.close();
  const word = event.target.closest("[data-lesson-word]");
  if (!word) return;
  event.stopPropagation();
  const s = items.find(x => x.id === activeLessonId);
  const entry = lessonNotes.get(word.dataset.lessonWord);
  if (entry && s) showPop(word, noteHtml(entry, s.sentenceIndex || 0, { bare: true }));
});
lesson.addEventListener("cancel", event => {
  event.preventDefault();
  if ($("#pop")?.classList.contains("show")) hidePop();
  else lesson.close();
});
lesson.addEventListener("close", () => {
  activeLessonId = null;
  hidePop();
  document.body.insertBefore($("#pop"), lesson);
});

document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !lesson.open) hidePop();
  if (e.key !== "Enter") return;
  const input = e.target.closest("[data-practice-input]");
  if (!input) return;
  e.preventDefault();
  checkSentence(input.dataset.practiceInput);
});

document.addEventListener("click", async e => {
  const sp = e.target.closest("[data-speak]");
  if (sp) {
    e.stopPropagation();
    speak(sp.dataset.speak);
    return;
  }
  const sv = e.target.closest("[data-save]");
  if (sv) {
    e.stopPropagation();
    const s = lesson.contains(sv)
      ? items.find(x => x.id === activeLessonId)
      : activePopSentence;
    if (!s) return;
    const { cue, source } = sentenceCueAndSource(s);
    const entry = lesson.contains(sv) ? lessonNotes.get(sv.dataset.save) : null;
    try {
      await toggleSaved(sv, cue, source, entry);
    } catch (error) {
      if (lesson.contains(sv)) $("#lessonStatus").textContent = error.message;
      else toast(error.message);
    }
    return;
  }
  const word = e.target.closest(".sentence-en .w");
  if (word) {
    e.stopPropagation();
    const card = word.closest("[data-sid]");
    const s = card && items.find(x => x.id === card.dataset.sid);
    if (!s) return;
    activePopSentence = s;
    const { cue } = sentenceCueAndSource(s);
    return showWordCard(word, cue);
  }
  if (!e.target.closest(".pop")) hidePop();

  const pl = e.target.closest("[data-play]");
  if (pl) {
    playClip(items.find(s => s.id === pl.dataset.play));
    return;
  }
  const az = e.target.closest("[data-analyze]");
  if (az) {
    const s = items.find(x => x.id === az.dataset.analyze);
    if (s) openLesson(s);
    return;
  }
  const cp = e.target.closest("[data-copy]");
  if (cp) {
    const s = items.find(x => x.id === cp.dataset.copy);
    if (s) await copySentence(s);
    return;
  }
  const hint = e.target.closest("[data-hint]");
  if (hint) {
    const id = hint.dataset.hint;
    const input = document.querySelector(`[data-practice-input="${CSS.escape(id)}"]`);
    const prev = practiceState.get(id) || {};
    practiceState.set(id, { ...prev, typed: input ? input.value : (prev.typed || ""), showHint: !prev.showHint });
    render();
    return;
  }
  const chk = e.target.closest("[data-practice-check]");
  if (chk) {
    checkSentence(chk.dataset.practiceCheck);
    return;
  }
  const del = e.target.closest("[data-del]");
  if (del) {
    const s = items.find(x => x.id === del.dataset.del);
    if (!s) return;
    if (!await confirmDialog("确定删除这条金句吗？", { detail: s.text, ok: "删除", danger: true })) return;
    try {
      await api(`/api/sentences/${encodeURIComponent(s.id)}`, { method: "DELETE" });
      items = items.filter(x => x.id !== s.id);
      practiceState.delete(s.id);
      render();
      toast("已删除");
    } catch (error) {
      toast(error.message);
    }
  }
});

window.addEventListener("profilechange", () => {
  lessonCache.clear();
  loadSavedWords().then(render);
});

Promise.all([
  api("/api/sentences").then(v => { items = v; }).catch(err => { toast(err.message); items = []; }),
  loadSavedWords(),
]).then(render);
