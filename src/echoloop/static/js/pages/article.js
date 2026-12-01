import { subscribeReadingEnrichment, waitForJob } from "/static/js/shared/jobs.js";
import { closePhenomenonPopover, ensureConnectedSpeechPreferences, fetchConnectedSpeech, renderConnectedSpeechLine } from "/static/js/shared/connected_speech.js";

const id = decodeURIComponent(location.pathname.split("/").pop());
function readPagedFlag() {
  try { return localStorage.getItem("readingPaged") !== "0"; } catch { return true; }
}
function readMarksFlag() {
  try {
    const stored = localStorage.getItem("readingMarks");
    if (stored === "1") return true;
    if (stored === "0") return false;
  } catch {}
  return readPreference("marks");
}
let data = null, cues = [], zhOn = storedFlag("readingZh"), marksOn = readMarksFlag(), pageReady = false;
let pagedOn = readPagedFlag(), pages = [], currentPage = 0;
let connectedSpeechOn = (() => { try { return localStorage.getItem("articleConnectedSpeech") === "1"; } catch { return false; } })();
const connectedSpeechSentences = new Set(), connectedSpeechCache = new Map(), connectedSpeechPending = new Set();
let connectedSpeechScrollFrame = 0;
const connectedSpeechOptions = () => ({ accent: readPreference("csAccent"), style: readPreference("csStyle"), display_mode: readPreference("csDisplay") });
const connectedSpeechKey = cue => JSON.stringify([cue.text, connectedSpeechOptions()]);
function cachedConnectedSpeech(cue) {
  const entry = connectedSpeechCache.get(cue.i);
  return entry?.key === connectedSpeechKey(cue) ? entry.result : null;
}
let lessonIndex = -1, lessonRequest = 0, lessonPendingKey = null, lessonNotes = new Map();
const lessonCache = new Map(), translatedSentences = new Set(), hiddenBilingualSentences = new Set();
let toolbarIndex = -1, selectedIndex = -1, toolbarTimer = null, toolbarSwitchTimer = null;
let highlights = [], highlightsByCue = new Map();
let hlToolbarState = null, hlDragActive = false, suppressNextHlCloseClick = false, suppressBodyHlClick = false;
let speechRun = 0, speechIndex = -1, readingAll = false, utterance = null;
let chapterCompleted = false, chapterSaving = false;
let bookChapters = [], bookProgress = null, progressReady = false, progressSentence = 0, progressTimer;
let unsubscribeEnrichment = null, enrichmentRequest = 0, summaryData = null, summaryLoading = false;
const widePanel = matchMedia("(min-width: 1281px)");

function formatBookLang(code) {
  const map = { en: "英文", fr: "法文", de: "德文", es: "西班牙文", it: "意大利文", ru: "俄文", ja: "日文", zh: "中文", la: "拉丁文", el: "希腊文", grc: "古希腊文", pt: "葡萄牙文", ar: "阿拉伯文" };
  const key = String(code || "").trim().toLowerCase();
  return key ? (map[key] || key.toUpperCase()) : "";
}
function showMeta() {
  if (!data) return;
  const words = cues.reduce((sum, cue) => sum + [...cue.text.matchAll(WORD_RE)].length, 0);
  const marks = cues.reduce((sum, cue) => sum + visibleMarks(cue).length, 0);
  const aligned = cues.some(cue => cue.seg?.length);
  const classicParts = data.classicBook ? [
    data.classicBook.author,
    data.classicBook.firstPublishedYear ? `${data.classicBook.firstPublishedYear}年首版` : "",
    data.classicBook.originalLanguage ? `原著 ${formatBookLang(data.classicBook.originalLanguage)}` : "",
    data.classicBook.textLanguage ? `文本 ${formatBookLang(data.classicBook.textLanguage)}` : "",
    data.classicBook.translator ? `译者 ${data.classicBook.translator}` : "",
  ].filter(Boolean) : [];
  const prefix = [...classicParts, data.sourceName, data.category, data.publishedAt].filter(Boolean);
  const stats = `${words} 词 · 约 ${Math.max(1, Math.ceil(words / 200))} 分钟 · ${marks} 处重点`;
  $("#meta").textContent = prefix.length ? `${prefix.join(" · ")} · ${stats}` : stats;
  $("#translationLabel").textContent = `${translationName(data.lang)}：${translationLabel(data.translator, data.translatorModel, aligned)}`;
  showLanguageNotice($("#langNotice"), data.lang, "这篇文章", retranslate);
}
function setSize(value, persist = true) {
  const size = Math.max(.8, Math.min(1.8, Math.round((Number(value) || 1) * 10) / 10));
  if (persist) localStorage.setItem("textSize", size);
  document.documentElement.style.setProperty("--text-scale", size);
  $("#sizeDown").disabled = size <= .8;
  $("#sizeUp").disabled = size >= 1.8;
  repaginate();
}
function setEyeCare(on, persist = true) {
  const enabled = Boolean(on);
  if (persist) storeFlag("readingEyeCare", enabled);
  if (enabled) document.body.dataset.eyecare = "1";
  else delete document.body.dataset.eyecare;
  $("#eyeCareBtn").setAttribute("aria-pressed", String(enabled));
}
function setTab(tab, focus = false) {
  const lesson = tab === "lesson";
  for (const [button, selected] of [[$("#tabLesson"), lesson], [$("#tabFocus"), !lesson]]) {
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
    if (selected && focus) button.focus();
  }
  $("#lessonPanel").hidden = !lesson;
  $("#focusPanel").hidden = lesson;
  $("#lessonFoot").hidden = !lesson || lessonIndex < 0;
}
function setPanel(open) {
  const wasHidden = $("#companion").hidden;
  const focusTab = open && wasHidden && !widePanel.matches;
  $("#companion").hidden = !open;
  $("#articleLayout").classList.toggle("article-panel-closed", !open);
  $("#panelBtn").setAttribute("aria-expanded", String(open));
  $("#panelBackdrop").hidden = !open || widePanel.matches;
  $("#bilingualMode").setAttribute("aria-pressed", String(!open));
  $("#sentenceMode").setAttribute("aria-pressed", String(open));
  if (focusTab) $('[role="tab"][aria-selected="true"]', $("#companion")).focus({ preventScroll: true });
  if (wasHidden === open) repaginate();
}
function closeWordCard() {
  ++wordCardSeq;
  hidePop();
}
function hideToolbar() {
  clearTimeout(toolbarTimer);
  clearTimeout(toolbarSwitchTimer);
  $("#sentToolbar").hidden = true;
  toolbarIndex = -1;
}
function scheduleHideToolbar() {
  clearTimeout(toolbarTimer);
  toolbarTimer = setTimeout(() => {
    if (!$("#sentToolbar").contains(document.activeElement) &&
        !document.querySelector(".article-body .sent:focus")) hideToolbar();
  }, 250);
}
function updateToolbar() {
  const cue = cues[toolbarIndex];
  if (!cue) return;
  const translated = zhOn ? !hiddenBilingualSentences.has(toolbarIndex) : translatedSentences.has(toolbarIndex);
  $("#sentTranslate").setAttribute("aria-pressed", String(translated));
  $("#sentTranslate").setAttribute("aria-label", translated ? "隐藏本句译文" : "显示本句译文");
  const speechButton = $("#sentConnectedSpeech");
  if (speechButton) {
    const active = connectedSpeechOn || connectedSpeechSentences.has(toolbarIndex);
    speechButton.disabled = connectedSpeechOn;
    speechButton.setAttribute("aria-pressed", String(active));
    speechButton.setAttribute("aria-label", connectedSpeechOn ? "当前页连读标注已开启" : active ? "关闭本句连读标注" : "只对本句开启连读标注");
    speechButton.textContent = active ? "连读中" : "连读";
  }
  const saved = savedSentences.has(cue.text);
  const button = $("#sentSave");
  button.dataset.saveSent = toolbarIndex;
  button.dataset.text = cue.text;
  showSentenceSaved(button, saved);
  button.setAttribute("aria-label", saved ? "取消收藏本句" : "收藏本句");
}
function positionToolbar() {
  const sentence = document.getElementById(`s${toolbarIndex}`);
  const toolbar = $("#sentToolbar");
  if (!sentence || toolbar.hidden) return;
  toolbar.classList.remove("article-toolbar-side");
  const rect = sentence.getBoundingClientRect();
  const width = toolbar.offsetWidth, height = toolbar.offsetHeight;
  const top = rect.top >= height + 12 ? rect.top - height - 7 : rect.bottom + 7;
  const left = Math.max(8, Math.min(rect.left, innerWidth - width - 8));
  const boundedTop = Math.max(8, Math.min(top, innerHeight - height - 8));
  const paragraph = sentence.closest(".para");
  const paragraphs = [paragraph?.previousElementSibling, paragraph, paragraph?.nextElementSibling].filter(Boolean);
  const covered = paragraphs.some(element => [...element.querySelectorAll(".sent-en, .sent-zh, .article-sent-translation")]
    .some(text => [...text.getClientRects()].some(box => left < box.right && left + width > box.left
      && boundedTop < box.bottom && boundedTop + height > box.top)));
  if (covered) {
    toolbar.classList.add("article-toolbar-side");
    toolbar.style.left = `${Math.max(6, $("#body").getBoundingClientRect().left - toolbar.offsetWidth - 8)}px`;
    toolbar.style.top = `${Math.max(8, Math.min(rect.top, innerHeight - toolbar.offsetHeight - 8))}px`;
  } else {
    toolbar.style.left = `${left}px`;
    toolbar.style.top = `${boundedTop}px`;
  }
}
function showToolbar(sentence) {
  const index = Number(sentence.dataset.i);
  if (!cues[index]) return;
  clearTimeout(toolbarTimer);
  clearTimeout(toolbarSwitchTimer);
  toolbarIndex = index;
  $("#sentToolbar").hidden = false;
  updateToolbar();
  positionToolbar();
}
function refreshSentenceSaved(index) {
  const sentence = document.getElementById(`s${index}`);
  if (!sentence || !cues[index]) return;
  sentence.classList.toggle("article-saved-sent", savedSentences.has(cues[index].text));
  if (toolbarIndex === index) updateToolbar();
}
function rebuildHighlightIndex() {
  highlightsByCue = new Map();
  for (const hl of highlights) {
    if (!hl || !Number.isInteger(hl.cueIndex)) continue;
    const list = highlightsByCue.get(hl.cueIndex) || [];
    list.push(hl);
    highlightsByCue.set(hl.cueIndex, list);
  }
  for (const list of highlightsByCue.values()) {
    list.sort((a, b) => a.start - b.start || (a.createdAt || 0) - (b.createdAt || 0));
  }
}
async function loadHighlights() {
  try {
    const list = await api(`/api/reading/${encodeURIComponent(id)}/highlights`);
    highlights = Array.isArray(list) ? list : [];
  } catch {
    highlights = [];
  }
  rebuildHighlightIndex();
}
function hlOpenTag(hl) {
  return `<mark class="user-hl" data-hl-id="${esc(hl.id)}" data-hl-color="${esc(hl.color || "yellow")}" data-has-note="${hl.note ? "1" : "0"}"${hl.note ? ` title="${esc(hl.note)}"` : ""}>`;
}
function finalizeHlParts(html) {
  const counts = new Map();
  const idRe = /<mark class="user-hl" data-hl-id="([^"]+)"/g;
  for (const m of html.matchAll(idRe)) counts.set(m[1], (counts.get(m[1]) || 0) + 1);
  if (![...counts.values()].some(count => count > 1)) return html;
  const seen = new Map();
  return html.replace(/<mark class="user-hl" data-hl-id="([^"]+)"/g, (full, hlId) => {
    const total = counts.get(hlId) || 1;
    if (total <= 1) return full;
    const idx = seen.get(hlId) || 0;
    seen.set(hlId, idx + 1);
    const part = idx === 0 ? "start" : idx === total - 1 ? "end" : "mid";
    return `${full} data-hl-part="${part}"`;
  });
}
function renderSentenceMarked(text, sysMarks = [], userHls = []) {
  if (!userHls.length) return renderMarked(text, sysMarks);
  const len = text.length;
  const normSys = [...sysMarks].map(m => ({ ...m, s: Math.max(0, Math.min(len, m.s)), e: Math.max(0, Math.min(len, m.e)) }))
    .filter(m => m.s < m.e).sort((a, b) => a.s - b.s);
  const normUser = [...userHls].map(h => ({ ...h, start: Math.max(0, Math.min(len, h.start)), end: Math.max(0, Math.min(len, h.end)) }))
    .filter(h => h.start < h.end);
  const topHlAt = pos => {
    for (let i = normUser.length - 1; i >= 0; i--) {
      if (normUser[i].start <= pos && pos < normUser[i].end) return normUser[i];
    }
    return null;
  };
  const wrapUserSlices = (a, b) => {
    const cuts = new Set([a, b]);
    for (const h of normUser) {
      if (h.start > a && h.start < b) cuts.add(h.start);
      if (h.end > a && h.end < b) cuts.add(h.end);
    }
    const pts = [...cuts].sort((x, y) => x - y);
    let out = "";
    for (let i = 0; i < pts.length - 1; i++) {
      const s = pts[i], e = pts[i + 1];
      const hl = topHlAt(s);
      const chunk = esc(text.slice(s, e));
      out += hl ? `${hlOpenTag(hl)}${chunk}</mark>` : chunk;
    }
    return out;
  };
  const wordMatches = [...text.matchAll(WORD_RE)].map((m, k) => ({
    s: m.index, e: m.index + m[0].length, raw: m[0], k,
  }));
  const renderSegment = (segStart, segEnd, inSysMark) => {
    const units = [];
    const pushGap = (ga, gb) => {
      if (ga >= gb) return;
      const cuts = new Set([ga, gb]);
      for (const h of normUser) {
        if (h.start > ga && h.start < gb) cuts.add(h.start);
        if (h.end > ga && h.end < gb) cuts.add(h.end);
      }
      const pts = [...cuts].sort((x, y) => x - y);
      for (let i = 0; i < pts.length - 1; i++) {
        const s = pts[i], e = pts[i + 1];
        units.push({ html: esc(text.slice(s, e)), hl: topHlAt(s) });
      }
    };
    let cursor = segStart;
    for (const w of wordMatches) {
      if (w.e <= segStart) continue;
      if (w.s >= segEnd) break;
      const ws = Math.max(segStart, w.s), we = Math.min(segEnd, w.e);
      pushGap(cursor, ws);
      const rawLookup = w.raw.replaceAll("’", "'");
      const isLearning = learningVocab.has(rawLookup.toLowerCase());
      const hasInnerCut = normUser.some(h => (h.start > ws && h.start < we) || (h.end > ws && h.end < we));
      const inner = hasInnerCut ? wrapUserSlices(ws, we) : esc(text.slice(ws, we));
      const wordSpan = inSysMark
        ? `<span${isLearning ? ' class="is-learning"' : ""} data-k="${w.k}">${inner}</span>`
        : `<span class="w${isLearning ? " is-learning" : ""}" data-w="${esc(rawLookup)}" data-k="${w.k}">${inner}</span>`;
      units.push({ html: wordSpan, hl: hasInnerCut ? null : topHlAt(ws) });
      cursor = we;
    }
    pushGap(cursor, segEnd);
    let out = "";
    for (let i = 0; i < units.length;) {
      const hl = units[i].hl;
      let j = i + 1;
      let group = units[i].html;
      while (j < units.length && (units[j].hl?.id || null) === (hl?.id || null)) {
        group += units[j].html;
        j++;
      }
      out += hl ? `${hlOpenTag(hl)}${group}</mark>` : group;
      i = j;
    }
    return out;
  };
  let html = "", pos = 0;
  for (const m of normSys) {
    if (m.s < pos) continue;
    if (m.s > pos) html += renderSegment(pos, m.s, false);
    html += `<mark class="${esc(m.type)}" data-key="${esc(m.key)}">${renderSegment(m.s, m.e, true)}</mark>`;
    pos = m.e;
  }
  if (pos < len) html += renderSegment(pos, len, false);
  return finalizeHlParts(html);
}
function renderSentenceInterlinear(text, marks = [], gloss = [], seg = [], userHls = []) {
  gloss = gloss || []; seg = seg || [];
  const matches = [...text.matchAll(WORD_RE)];
  const sortedMarks = [...marks].sort((a, b) => a.s - b.s);
  const markAt = (s, e) => sortedMarks.find(m => m.s <= s && e <= m.e);
  const segAt = (s, e) => seg.findIndex(g => g.s <= s && e <= g.e);
  const normUser = [...userHls].map(h => ({ ...h, start: Math.max(0, Math.min(text.length, h.start)), end: Math.max(0, Math.min(text.length, h.end)) }))
    .filter(h => h.start < h.end);
  const topHlAt = pos => {
    for (let i = normUser.length - 1; i >= 0; i--) {
      if (normUser[i].start <= pos && pos < normUser[i].end) return normUser[i];
    }
    return null;
  };
  const wrapSlice = (a, b) => {
    if (a >= b) return "";
    if (!normUser.length) return esc(text.slice(a, b));
    const cuts = new Set([a, b]);
    for (const h of normUser) {
      if (h.start > a && h.start < b) cuts.add(h.start);
      if (h.end > a && h.end < b) cuts.add(h.end);
    }
    const pts = [...cuts].sort((x, y) => x - y);
    let out = "";
    for (let i = 0; i < pts.length - 1; i++) {
      const s = pts[i], e = pts[i + 1];
      const hl = topHlAt(s);
      const chunk = esc(text.slice(s, e));
      out += hl ? `${hlOpenTag(hl)}${chunk}</mark>` : chunk;
    }
    return out;
  };
  const groups = [];
  let group = null;
  const lead = text.slice(0, matches[0]?.index ?? text.length).trim();
  if (lead) {
    const leadStart = text.indexOf(lead);
    groups.push({ html: `<span data-s="${leadStart}">${wrapSlice(leadStart, leadStart + lead.length)}</span>`, zh: "", id: "lead" });
  }
  matches.forEach((m, k) => {
    const s = m.index, e = s + m[0].length;
    const next = matches[k + 1]?.index ?? text.length;
    const [, attach, rest] = text.slice(e, next).match(/^(\S*)\s*([\s\S]*?)\s*$/);
    const si = segAt(s, e);
    const mark = markAt(s, e);
    const rawLookup = m[0].replaceAll("’", "'");
    const isLearning = learningVocab.has(rawLookup.toLowerCase());
    const innerWord = wrapSlice(s, e);
    let word = mark
      ? `<mark class="${mark.type}" data-key="${esc(mark.key)}"><span${isLearning ? ' class="is-learning"' : ""} data-k="${k}" data-s="${s}">${innerWord}</span></mark>`
      : `<span class="w${isLearning ? " is-learning" : ""}" data-w="${esc(rawLookup)}" data-k="${k}" data-s="${s}">${innerWord}</span>`;
    if (attach) word += `<span data-s="${e}">${wrapSlice(e, e + attach.length)}</span>`;
    if (si >= 0 && group && group.id === si) group.html += " " + word;
    else {
      group = { html: word, zh: si >= 0 ? seg[si].zh : (gloss[k] || ""), id: si >= 0 ? si : `w${k}`, phrase: si >= 0 };
      groups.push(group);
    }
    if (rest) {
      const restStart = text.indexOf(rest, e + attach.length);
      const restHtml = `<span data-s="${restStart}">${wrapSlice(restStart, restStart + rest.length)}</span>`;
      if (si >= 0 && next <= seg[si].e) group.html += " " + restHtml;
      else { group = { html: restHtml, zh: "", id: `x${k}` }; groups.push(group); }
    }
  });
  return finalizeHlParts(groups.map(g => `<span class="ic${g.phrase ? " ic-phrase" : ""}"><span class="ic-en">${g.html}</span>` +
    `<span class="ic-zh"${g.zh ? ` title="${g.phrase ? SOURCE_PHRASE : SOURCE_DICT}"` : ""}>${g.zh ? esc(g.zh) : "&nbsp;"}</span></span>`).join(""));
}
function sentenceContent(cue, forMeasure = false) {
  const bilingual = zhOn && !hiddenBilingualSentences.has(cue.i);
  const connected = connectedSpeechOn || connectedSpeechSentences.has(cue.i);
  const layered = !connected && bilingual && interlinearFor(cue, data.translator);
  const marks = marksOn ? visibleMarks(cue) : [];
  const userHls = highlightsByCue.get(cue.i) || [];
  const cached = connected && forMeasure ? cachedConnectedSpeech(cue) : null;
  const measuredLine = cached
    ? renderConnectedSpeechLine(cached, cue, {
      sentenceId: cue.i + 1, measure: true,
      markedHtml: renderSentenceMarked(cue.text, marks, userHls),
    }).outerHTML : null;
  const english = measuredLine || (layered
    ? renderSentenceInterlinear(cue.text, marks, cue.gl, cue.seg, userHls)
    : renderSentenceMarked(cue.text, marks, userHls));
  const translation = bilingual && (connected || !layered) ? `<span class="sent-zh"${zhLowAttrs(cue)}>${esc(cue.zh || "")}</span>` : "";
  const singleVisible = !zhOn && translatedSentences.has(cue.i);
  return `<span class="sent-en${layered ? " interlinear" : ""}" lang="en">${english}</span>${translation}<span class="article-sent-translation" ${singleVisible ? "" : "hidden"}>${esc(cue.zh || "暂无译文")}</span>`;
}
function sentenceWordTargets(root) {
  return $$(".w[data-w], mark[data-key]", root).filter(word =>
    !word.classList.contains("cs-word") && !(word.matches("mark[data-key]") && word.closest(".cs-word"))
  );
}
function setupSentenceWords(root = $("#body")) {
  for (const word of sentenceWordTargets(root)) {
    word.tabIndex = -1;
    word.setAttribute("role", "button");
    word.setAttribute("aria-label", `查词：${word.dataset.w || word.textContent}`);
  }
}
function updateSentenceDom(cueIndex) {
  const sentence = document.getElementById(`s${cueIndex}`);
  if (!sentence || !cues[cueIndex]) return;
  sentence.classList.toggle("article-saved-sent", savedSentences.has(cues[cueIndex].text));
  sentence.innerHTML = sentenceContent(cues[cueIndex]);
  const cached = cachedConnectedSpeech(cues[cueIndex]);
  if (connectedSpeechActive(cueIndex) && cached) applyConnectedSpeechToSentence(sentence, cues[cueIndex], cached);
  setupSentenceWords(sentence);
}
const loadedImages = new Set();
let resizeRepaginateTimer = null;
function buildImgByPara(activeParas) {
  const imgByPara = new Map();
  for (const img of (data?.inlineImages || [])) {
    if (!img?.localUrl) continue;
    const idx = Math.max(0, Math.min(Number(img.afterParagraphIndex) || 0, Math.max(0, activeParas.length - 1)));
    if (!imgByPara.has(idx)) imgByPara.set(idx, []);
    imgByPara.get(idx).push(img);
  }
  return imgByPara;
}
function paraHtml(group, paraIdx, imgByPara, bilingual = zhOn, forMeasure = false, hasImages = true) {
  const pHtml = `<p class="para"${forMeasure ? ` data-measure-para="${paraIdx}"` : ""}>${group.map(cue => forMeasure
    ? `<span class="sent" data-measure-cue="${cue.i}">${sentenceContent(cue, true)}</span>`
    : `<span class="sent${speechIndex === cue.i ? " article-speaking" : ""}${savedSentences.has(cue.text) ? " article-saved-sent" : ""}" id="s${cue.i}" data-i="${cue.i}" tabindex="0" aria-label="第 ${cue.i + 1} 句：${esc(cue.text)}。按 Enter 打开句子操作，按方向键查词">${sentenceContent(cue)}</span>`
  ).join(bilingual ? "" : " ")}</p>`;
  const figs = hasImages ? (imgByPara.get(paraIdx) || []).map(img => `
    <figure class="article-inline-figure"${forMeasure ? ` data-measure-para="${paraIdx}"` : ""}>
      <img src="${esc(img.localUrl)}" alt="${esc(img.alt || "")}"${forMeasure ? "" : ' loading="lazy"'} onerror="this.parentElement.remove()">
      ${img.caption ? `<figcaption>${esc(img.caption)}</figcaption>` : ""}
    </figure>`).join("") : "";
  return pHtml + figs;
}
function buildPagesByWords(activeParas, bilingual = zhOn) {
  if (!activeParas.length) return [];
  const budget = bilingual ? 220 : 320;
  const result = [];
  let current = [];
  let currentWords = 0;
  for (let paraIdx = 0; paraIdx < activeParas.length; paraIdx++) {
    const group = activeParas[paraIdx];
    const words = group.reduce((sum, cue) => sum + [...cue.text.matchAll(WORD_RE)].length, 0);
    if (current.length > 0 && currentWords + words > budget && !(currentWords < 25 && currentWords + words <= budget * 1.35)) {
      result.push(current);
      current = [];
      currentWords = 0;
    }
    current.push({ paraIdx, cues: group, hasImages: true });
    currentWords += words;
  }
  if (current.length) result.push(current);
  return result;
}
function measurePageBudgets() {
  const bodyEl = $("#body");
  const paper = $(".article-paper");
  const pager = $("#bookPager");
  const cover = $("#articleCover");
  if (!bodyEl || !paper || !pagedOn) return null;
  const wasPagerHidden = pager ? pager.hidden : true;
  const wasCoverHidden = cover ? cover.hidden : true;
  if (pager && wasPagerHidden) {
    if ($("#pageSelect") && !$("#pageSelect").options.length) {
      $("#pageSelect").innerHTML = '<option value="0">1</option>';
    }
    pager.hidden = false;
  }
  const paperRect = paper.getBoundingClientRect();
  const paperStyle = getComputedStyle(paper);
  const paperInnerHeight = paperRect.height
    - (parseFloat(paperStyle.borderTopWidth) || 0)
    - (parseFloat(paperStyle.borderBottomWidth) || 0)
    - (parseFloat(paperStyle.paddingTop) || 0)
    - (parseFloat(paperStyle.paddingBottom) || 0);
  let pagerHeight = 0;
  if (pager) {
    const pagerStyle = getComputedStyle(pager);
    pagerHeight = pager.getBoundingClientRect().height
      + (parseFloat(pagerStyle.marginTop) || 0)
      + (parseFloat(pagerStyle.marginBottom) || 0);
  }
  let coverHeight = 0;
  if (cover && data?.coverImageLocal) {
    const coverImg = $("#articleCoverImg");
    if (coverImg && coverImg.getAttribute("src") !== data.coverImageLocal) {
      coverImg.alt = data.title || "";
      coverImg.src = data.coverImageLocal;
    }
    if (wasCoverHidden) cover.hidden = false;
    const coverStyle = getComputedStyle(cover);
    coverHeight = cover.getBoundingClientRect().height
      + (parseFloat(coverStyle.marginTop) || 0)
      + (parseFloat(coverStyle.marginBottom) || 0);
    if (wasCoverHidden) cover.hidden = true;
  }
  if (pager && wasPagerHidden) pager.hidden = true;
  const paperInnerWidth = paperRect.width
    - (parseFloat(paperStyle.borderLeftWidth) || 0)
    - (parseFloat(paperStyle.borderRightWidth) || 0)
    - (parseFloat(paperStyle.paddingLeft) || 0)
    - (parseFloat(paperStyle.paddingRight) || 0);
  const bodyRectW = bodyEl.getBoundingClientRect().width;
  const bodyMaxW = parseFloat(getComputedStyle(bodyEl).maxWidth);
  const fallbackW = Number.isFinite(bodyMaxW) ? Math.min(paperInnerWidth, bodyMaxW) : paperInnerWidth;
  const bodyWidth = Math.floor(bodyRectW > 0 ? bodyRectW : fallbackW);
  const baseBudget = Math.floor(paperInnerHeight - pagerHeight - 4);
  if (baseBudget <= 0 || bodyWidth <= 0) return null;
  return {
    bodyWidth,
    firstPageHeight: Math.max(80, Math.floor(baseBudget - coverHeight)),
    nextPageHeight: Math.max(80, baseBudget),
  };
}
function buildPages(activeParas, bilingual = zhOn, imgByPara = buildImgByPara(activeParas)) {
  if (!activeParas.length) return [];
  if (!pagedOn) return buildPagesByWords(activeParas, bilingual);
  const budgets = measurePageBudgets();
  if (!budgets) return buildPagesByWords(activeParas, bilingual);
  const paper = $(".article-paper");
  const probe = document.createElement("div");
  probe.className = `article-body${bilingual ? " zh-on" : ""}${marksOn ? "" : " no-marks"}`;
  probe.setAttribute("aria-hidden", "true");
  probe.style.cssText = `position:fixed;left:-99999px;top:0;visibility:hidden;pointer-events:none;flex:none;height:auto;max-height:none;overflow:visible;width:${budgets.bodyWidth}px;max-width:${budgets.bodyWidth}px;`;
  probe.innerHTML = activeParas.map((group, paraIdx) => paraHtml(group, paraIdx, imgByPara, bilingual, true)).join("");
  paper.appendChild(probe);
  let probeRect = probe.getBoundingClientRect();
  const measureSlice = (group, paraIdx) => {
    const pEl = probe.querySelector(`p[data-measure-para="${paraIdx}"]`);
    const figEls = [...probe.querySelectorAll(`figure[data-measure-para="${paraIdx}"]`)];
    const pRect = pEl ? pEl.getBoundingClientRect() : null;
    const pTop = pRect ? pRect.top - probeRect.top : 0;
    const pBottom = pRect ? pRect.bottom - probeRect.top : 0;
    const lastFig = figEls.at(-1);
    const figMargin = lastFig ? (parseFloat(getComputedStyle(lastFig).marginBottom) || 0) : 0;
    const figEnd = lastFig ? lastFig.getBoundingClientRect().bottom - probeRect.top + figMargin : pBottom;
    const cueMetrics = group.map(cue => {
      const sEl = pEl?.querySelector(`[data-measure-cue="${cue.i}"]`);
      if (!sEl) return { cue, bottom: 0 };
      return { cue, bottom: sEl.getBoundingClientRect().bottom - probeRect.top - pTop };
    });
    const lastSpanBottom = cueMetrics.at(-1)?.bottom ?? 0;
    const pHeight = pRect ? Math.max(0, pBottom - pTop) : lastSpanBottom;
    const halfLead = Math.max(0, pHeight - lastSpanBottom);
    const figHeight = Math.max(pHeight, figEnd - pTop);
    return { paraIdx, cues: group, cueMetrics, pTop, rawEnd: figEnd, pHeight, figHeight, halfLead, hasImg: figEls.length > 0, gapAfter: 0 };
  };
  const units = activeParas.map((group, paraIdx) => measureSlice(group, paraIdx));
  for (let i = 0; i < units.length - 1; i++) {
    units[i].gapAfter = Math.max(0, units[i + 1].pTop - units[i].rawEnd);
  }
  const paraGaps = units.map(u => u.gapAfter);
  const fitsPageInProbe = (entries, budget) => {
    probe.innerHTML = entries.map(({ paraIdx, cues: group, hasImages }) => paraHtml(group, paraIdx, imgByPara, bilingual, true, hasImages)).join("");
    const total = probe.getBoundingClientRect().height;
    const lastFig = probe.querySelector("figure:last-child");
    const lastFigMargin = lastFig ? (parseFloat(getComputedStyle(lastFig).marginBottom) || 0) : 0;
    return Math.ceil(total + lastFigMargin) <= budget;
  };
  const prepSliceUnit = (cuesSlice, paraIdx) => {
    probe.innerHTML = paraHtml(cuesSlice, paraIdx, imgByPara, bilingual, true);
    probeRect = probe.getBoundingClientRect();
    const slice = measureSlice(cuesSlice, paraIdx);
    slice.gapAfter = paraGaps[paraIdx] || 0;
    return slice;
  };
  const queue = [...units];
  const result = [];
  let current = [];
  let usedHeight = 0;
  let prevGap = 0;
  const pageBudget = () => (result.length === 0 ? budgets.firstPageHeight : budgets.nextPageHeight);
  const commitPage = () => {
    if (!current.length) return;
    const budget = pageBudget();
    const overflow = [];
    while (current.length && !fitsPageInProbe(current, budget)) {
      const last = current.at(-1);
      if (current.length === 1 && last.cues.length === 1) break;
      const popped = last.cues.length === 1 ? current.pop() : null;
      const movedCues = popped ? popped.cues : [last.cues.pop()];
      const movedHasImg = popped ? popped.hasImages : last.hasImages;
      if (!popped) last.hasImages = false;
      if (overflow[0]?.paraIdx === last.paraIdx) {
        overflow[0].cues.unshift(...movedCues);
        overflow[0].hasImg ||= movedHasImg;
      } else {
        overflow.unshift({ paraIdx: last.paraIdx, cues: movedCues, hasImg: movedHasImg });
      }
    }
    result.push(current);
    current = [];
    usedHeight = 0;
    prevGap = 0;
    for (let i = overflow.length - 1; i >= 0; i--) {
      const item = overflow[i];
      if (queue[0]?.paraIdx === item.paraIdx) {
        queue[0] = prepSliceUnit([...item.cues, ...queue[0].cues], item.paraIdx);
      } else {
        queue.unshift(prepSliceUnit(item.cues, item.paraIdx));
      }
    }
  };
  while (queue.length || current.length) {
    if (!queue.length) {
      commitPage();
      continue;
    }
    const unit = queue[0];
    if (!unit.cueMetrics.length) {
      queue.shift();
      continue;
    }
    const addHeight = current.length === 0 ? 0 : prevGap;
    const avail = pageBudget() - usedHeight - addHeight;
    if (unit.figHeight <= avail) {
      queue.shift();
      current.push({ paraIdx: unit.paraIdx, cues: unit.cues, hasImages: unit.hasImg });
      usedHeight += addHeight + (unit.hasImg ? unit.figHeight : unit.pHeight);
      prevGap = unit.gapAfter;
      continue;
    }
    let end = 0;
    while (end < unit.cueMetrics.length) {
      const isLast = end === unit.cueMetrics.length - 1;
      const itemBottom = isLast && unit.hasImg
        ? unit.figHeight
        : unit.cueMetrics[end].bottom + unit.halfLead;
      if (itemBottom > avail) break;
      end++;
    }
    if (end > 0) {
      queue.shift();
      const hasImages = end === unit.cueMetrics.length && unit.hasImg;
      current.push({ paraIdx: unit.paraIdx, cues: unit.cues.slice(0, end), hasImages });
      const rest = unit.cues.slice(end);
      if (rest.length) queue.unshift(prepSliceUnit(rest, unit.paraIdx));
      commitPage();
    } else if (current.length > 0) {
      commitPage();
    } else {
      queue.shift();
      const hasImages = unit.cues.length === 1 && unit.hasImg;
      current.push({ paraIdx: unit.paraIdx, cues: [unit.cues[0]], hasImages });
      const rest = unit.cues.slice(1);
      if (rest.length) queue.unshift(prepSliceUnit(rest, unit.paraIdx));
      commitPage();
    }
  }
  probe.remove();
  return result;
}
function repaginate() {
  if (!pageReady || !pagedOn) return;
  const anchorIndex = pages[currentPage]?.[0]?.cues?.[0]?.i;
  render(anchorIndex);
}
function findPageForSentence(index) {
  return pages.findIndex(page => page.some(para => para.cues.some(cue => cue.i === index)));
}
function scrollToPaperTop() {
  const bodyEl = $("#body");
  if (bodyEl) bodyEl.scrollTop = 0;
  const paper = $(".article-paper");
  if (!paper) return;
  const top = paper.getBoundingClientRect().top + scrollY - 12;
  window.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
}
function updatePageModeUI() {
  document.body.classList.toggle("article-paged", pagedOn);
  const btn = $("#pageModeBtn");
  if (!btn) return;
  btn.setAttribute("aria-pressed", String(pagedOn));
  btn.setAttribute("aria-label", pagedOn ? "翻页模式" : "滚动模式");
  btn.title = pagedOn ? "当前：翻页阅读（点击切换为滚动）" : "当前：滚动阅读（点击切换为翻页）";
  const label = $("span", btn);
  if (label) label.textContent = pagedOn ? "翻页" : "滚动";
}
function visibleBookChapters() {
  return bookChapters.filter(chapter => (chapter.section || "body") !== "hidden");
}
function chapterNavNeighbors() {
  const visible = visibleBookChapters();
  const visIdx = visible.findIndex(chapter => chapter.chapterIndex === data?.chapterIndex);
  if (visIdx >= 0) {
    return { visible, current: visible[visIdx], previous: visible[visIdx - 1] || null, next: visible[visIdx + 1] || null };
  }
  const rawIdx = bookChapters.findIndex(chapter => chapter.chapterIndex === data?.chapterIndex);
  if (rawIdx < 0) return { visible, current: null, previous: null, next: null };
  let previous = null, next = null;
  for (let i = rawIdx - 1; i >= 0; i--) {
    if ((bookChapters[i].section || "body") !== "hidden") { previous = bookChapters[i]; break; }
  }
  for (let i = rawIdx + 1; i < bookChapters.length; i++) {
    if ((bookChapters[i].section || "body") !== "hidden") { next = bookChapters[i]; break; }
  }
  return { visible, current: bookChapters[rawIdx], previous, next };
}
function hasNextClassicChapter() {
  if (data?.section !== "classic" || !bookChapters.length) return false;
  return Boolean(chapterNavNeighbors().next);
}
function formatBookPageHint(ch, screenPage, totalScreenPages) {
  const pageStart = String(ch?.pageStart || "").trim();
  if (!pageStart) return null;
  const sec = ch.section || "body";
  if (sec !== "body" && ch.pageSource !== "manual") return null;
  const pageEnd = String(ch?.pageEnd || "").trim();
  const prefix = ch.pageSource === "estimated" ? "约 " : "";
  if (/^[1-9]\d*$/.test(pageStart)) {
    const p1 = Number(pageStart);
    const p2 = /^[1-9]\d*$/.test(pageEnd) ? Math.max(p1, Number(pageEnd)) : p1;
    const mapped = totalScreenPages > 1 && p2 > p1
      ? Math.min(p2, p1 + Math.floor(screenPage * (p2 - p1 + 1) / totalScreenPages))
      : p1;
    const range = p2 > p1 ? `P.${p1}–${p2}` : `P.${p1}`;
    return { text: `书页 ${prefix}P.${mapped}`, title: `本章对应书页 ${prefix}${range}` };
  }
  return { text: `书页 P.${pageStart}`, title: `本章对应书页 P.${pageStart}` };
}
function updatePager() {
  const pager = $("#bookPager");
  if (!pager) return;
  const show = pagedOn && pageReady && pages.length > 0;
  const edgePrev = $("#pageEdgePrev");
  const edgeNext = $("#pageEdgeNext");
  const showEdges = show && pages.length > 1;
  if (edgePrev) edgePrev.hidden = !showEdges || currentPage <= 0;
  if (edgeNext) edgeNext.hidden = !showEdges || currentPage >= pages.length - 1;
  pager.hidden = !show;
  if (!show) return;
  const total = pages.length;
  $("#pagePrev").disabled = currentPage <= 0;
  $("#pageNext").disabled = currentPage >= total - 1;
  const select = $("#pageSelect");
  if (select.options.length !== total) {
    select.innerHTML = Array.from({ length: total }, (_, i) => `<option value="${i}">${i + 1}</option>`).join("");
  }
  select.value = String(currentPage);
  $("#pageTotal").textContent = `/ ${total} 页`;
  const bookPageEl = $("#bookPageHint");
  if (bookPageEl) {
    const loadedCh = data?.section === "classic"
      ? (bookChapters.find(ch => ch.chapterIndex === data.chapterIndex) || {})
      : null;
    const mergedCh = data?.section === "classic" ? {
      section: loadedCh?.section || data.chapterSection || data.classicBook?.section || "body",
      pageStart: loadedCh?.pageStart || data.pageStart || data.classicBook?.pageStart || "",
      pageEnd: loadedCh?.pageEnd || data.pageEnd || data.classicBook?.pageEnd || "",
      pageSource: loadedCh?.pageSource || data.pageSource || data.classicBook?.pageSource || "",
    } : null;
    const info = mergedCh ? formatBookPageHint(mergedCh, currentPage, total) : null;
    bookPageEl.hidden = !info;
    bookPageEl.textContent = info?.text || "";
    bookPageEl.title = info?.title || "";
  }
  const hint = $("#pageChapterHint");
  if (hint) hint.hidden = true;
}
function updatePageExtras() {
  if (!pageReady) return;
  const onLastPage = !pagedOn || !pages.length || currentPage >= pages.length - 1;
  const summaryEl = $("#articleSummary");
  if (summaryEl) {
    summaryEl.hidden = !onLastPage;
    if (onLastPage && !summaryData && !summaryLoading) {
      loadSummary();
    }
  }
  if (data?.section === "classic" && bookChapters.length) {
    $("#chapterNav").hidden = !onLastPage;
  }
}
function setPage(nextPage, scroll = true) {
  if (!pagedOn || !pages.length) return;
  const clamped = Math.max(0, Math.min(nextPage, pages.length - 1));
  if (clamped === currentPage) return;
  const dir = clamped > currentPage ? "next" : "prev";
  currentPage = clamped;
  selectedIndex = -1;
  closeWordCard();
  render();
  const bodyEl = $("#body");
  if (bodyEl && readPreference("pageTurnAnim")) {
    bodyEl.classList.remove("turn-next", "turn-prev");
    void bodyEl.offsetWidth;
    bodyEl.classList.add(`turn-${dir}`);
  }
  const firstCue = pages[currentPage]?.[0]?.cues?.[0];
  if (firstCue) queueBookProgress(firstCue.i);
  if (scroll) scrollToPaperTop();
}
function setPagedMode(on, persist = true) {
  const enabled = Boolean(on);
  if (enabled === pagedOn && persist) return;
  let anchorIndex;
  if (pageReady) {
    if (pagedOn && !enabled) {
      anchorIndex = pages[currentPage]?.[0]?.cues?.[0]?.i;
    } else if (!pagedOn && enabled) {
      const visible = $$("#body .sent").find(sentence => sentence.getBoundingClientRect().bottom > 100);
      const parsed = Number(visible?.dataset.i);
      if (Number.isInteger(parsed) && parsed >= 0) anchorIndex = parsed;
    }
  }
  pagedOn = enabled;
  if (persist) storeFlag("readingPaged", enabled);
  if (pageReady) {
    render(anchorIndex);
    if (Number.isInteger(anchorIndex) && anchorIndex >= 0) {
      if (!enabled) document.getElementById(`s${anchorIndex}`)?.scrollIntoView({ block: "start", behavior: "auto" });
      else scrollToPaperTop();
    }
  } else {
    updatePageModeUI();
  }
}
function render(anchorCueIndex = undefined) {
  const focused = document.activeElement;
  const previousSentence = focused.closest?.("#body .sent");
  const previousWord = focused.closest?.("#body .w[data-w], #body mark[data-key]");
  const previousWordIndex = previousWord?.dataset.k ?? previousWord?.querySelector("[data-k]")?.dataset.k;
  hideToolbar();
  hideHighlightToolbar(true);
  updatePageModeUI();
  updateMarksUI();
  const paras = [];
  for (const cue of cues) (paras[cue.p || 0] ||= []).push(cue);
  const activeParas = paras.filter(Boolean);
  const imgByPara = buildImgByPara(activeParas);
  pages = buildPages(activeParas, zhOn, imgByPara);
  if (pagedOn && pages.length) {
    if (Number.isInteger(anchorCueIndex) && anchorCueIndex >= 0) {
      const target = findPageForSentence(anchorCueIndex);
      if (target >= 0) currentPage = target;
    }
    currentPage = Math.max(0, Math.min(currentPage, pages.length - 1));
  } else {
    currentPage = 0;
  }
  const renderEntries = pagedOn && pages.length
    ? pages[currentPage]
    : activeParas.map((group, paraIdx) => ({ paraIdx, cues: group, hasImages: true }));
  const bodyEl = $("#body");
  bodyEl.classList.toggle("zh-on", zhOn);
  bodyEl.classList.toggle("no-marks", !marksOn);
  bodyEl.innerHTML = renderEntries.map(({ paraIdx, cues: group, hasImages }) => paraHtml(group, paraIdx, imgByPara, zhOn, false, hasImages !== false)).join("");
  applyCachedConnectedSpeech(bodyEl);
  if (pagedOn) bodyEl.scrollTop = 0;
  setupSentenceWords(bodyEl);
  if (previousSentence) {
    const sentence = document.getElementById(previousSentence.id);
    const token = sentence && previousWordIndex !== undefined ? $(`[data-k="${previousWordIndex}"]`, sentence) : null;
    (token?.closest(".w[data-w], mark[data-key]") || sentence)?.focus({ preventScroll: true });
  }
  $("#englishBtn").setAttribute("aria-pressed", String(!zhOn));
  $("#bilingualBtn").setAttribute("aria-pressed", String(zhOn));
  renderCover();
  updatePager();
  updatePageExtras();
  updateProgress();
  if (connectedSpeechOn || connectedSpeechSentences.size) queueMicrotask(loadVisibleConnectedSpeech);
}

function connectedSpeechActive(index) {
  return connectedSpeechOn || connectedSpeechSentences.has(index);
}
function applyConnectedSpeechToSentence(sentence, cue, result) {
  const host = $(".sent-en", sentence);
  if (!host) return;
  const marks = marksOn ? visibleMarks(cue) : [];
  const markedHtml = renderSentenceMarked(cue.text, marks, highlightsByCue.get(cue.i) || []);
  host.classList.remove("interlinear");
  host.replaceChildren(renderConnectedSpeechLine(result, cue, { sentenceId: cue.i + 1, markedHtml }));
  host.dataset.csActive = "1";
  setupSentenceWords(sentence);
}
function applyCachedConnectedSpeech(root = $("#body")) {
  for (const sentence of $$(".sent[data-i]", root)) {
    const index = Number(sentence.dataset.i), cue = cues[index];
    if (!cue || !connectedSpeechActive(index) || sentence.querySelector(".sent-en[data-cs-active='1']")) continue;
    const cached = cachedConnectedSpeech(cue);
    if (cached) applyConnectedSpeechToSentence(sentence, cue, cached);
  }
}
function visibleConnectedSpeechSentences() {
  const all = $$("#body .sent[data-i]");
  if (pagedOn) return all;
  const paper = $(".article-paper")?.getBoundingClientRect();
  const top = Math.max(0, paper?.top ?? 0), bottom = Math.min(innerHeight, paper?.bottom ?? innerHeight);
  return all.filter(sentence => {
    const rect = sentence.getBoundingClientRect();
    return rect.bottom > top && rect.top < bottom;
  });
}
async function loadVisibleConnectedSpeech() {
  if (!connectedSpeechOn && !connectedSpeechSentences.size) return;
  await ensureConnectedSpeechPreferences();
  if (!connectedSpeechOn && !connectedSpeechSentences.size) return;
  const options = connectedSpeechOptions();
  const targets = visibleConnectedSpeechSentences().map(sentence => {
    const index = Number(sentence.dataset.i), cue = cues[index];
    if (!cue) return null;
    const key = JSON.stringify([cue.text, options]);
    return { index, cue, key, pendingKey: `${index}:${key}` };
  }).filter(item => item && connectedSpeechActive(item.index) && !cachedConnectedSpeech(item.cue) && !connectedSpeechPending.has(item.pendingKey));
  if (!targets.length) return;
  for (const item of targets) connectedSpeechPending.add(item.pendingKey);
  try {
    const results = await fetchConnectedSpeech(targets.map(({ cue }) => cue.text), options);
    let changed = false;
    targets.forEach(({ index, cue, key }, offset) => {
      const current = cues[index];
      if (!current || current.text !== cue.text || connectedSpeechKey(current) !== key) return;
      connectedSpeechCache.set(index, { key, result: results[offset] });
      const sentence = document.getElementById(`s${index}`);
      if (sentence && connectedSpeechActive(index)) {
        applyConnectedSpeechToSentence(sentence, current, results[offset]);
        changed = true;
      }
    });
    const restoreToolbar = toolbarIndex;
    if (changed && pagedOn) repaginate();
    if (changed && restoreToolbar >= 0) {
      const sentence = document.getElementById(`s${restoreToolbar}`);
      if (sentence) showToolbar(sentence);
    }
    if (changed) positionToolbar();
  } catch (error) {
    toast(error.message);
  } finally {
    for (const item of targets) connectedSpeechPending.delete(item.pendingKey);
  }
}
function scheduleConnectedSpeechLoad() {
  if ((!connectedSpeechOn && !connectedSpeechSentences.size) || connectedSpeechScrollFrame) return;
  connectedSpeechScrollFrame = requestAnimationFrame(() => {
    connectedSpeechScrollFrame = 0;
    loadVisibleConnectedSpeech();
  });
}
function refreshConnectedSpeechLayout() {
  const restoreToolbar = toolbarIndex;
  closePhenomenonPopover();
  repaginate();
  if (!pagedOn) render();
  if (restoreToolbar >= 0) {
    const sentence = document.getElementById(`s${restoreToolbar}`);
    if (sentence) showToolbar(sentence);
  }
  positionToolbar();
}
function setConnectedSpeechMode(enabled) {
  connectedSpeechOn = Boolean(enabled);
  try { localStorage.setItem("articleConnectedSpeech", connectedSpeechOn ? "1" : "0"); } catch {}
  $("#csModeBtn").setAttribute("aria-pressed", String(connectedSpeechOn));
  refreshConnectedSpeechLayout();
}
function renderFocusList() {
  const entries = new Map();
  for (const cue of cues) {
    for (const { key } of visibleMarks(cue)) {
      const note = cue.notes?.[key];
      if (note && !entries.has(key)) entries.set(key, { note, cue });
    }
  }
  const sortedHls = [...highlights].sort((a, b) => a.cueIndex - b.cueIndex || a.start - b.start || (a.createdAt || 0) - (b.createdAt || 0));
  $("#focusCount").textContent = sortedHls.length + entries.size;
  const hlHtml = sortedHls.length ? `
    <section class="article-focus-section" aria-label="我的标注与笔记">
      <h3 class="article-focus-heading">我的标注与笔记（${sortedHls.length}）</h3>
      ${sortedHls.map(hl => `
        <article class="article-hl-card">
          <div class="article-hl-card-body">
            <div class="article-hl-card-quote">
              <span class="article-hl-dot" data-hl-color="${esc(hl.color || "yellow")}" aria-hidden="true"></span>
              <span>${esc(hl.text)}</span>
            </div>
            ${hl.note ? `<div class="article-hl-card-note">${esc(hl.note)}</div>` : ""}
          </div>
          <div class="article-hl-card-foot">
            <button type="button" class="article-focus-source" data-focus-cue="${hl.cueIndex}">
              <span>第 ${hl.cueIndex + 1} 句</span><span>${esc(cues[hl.cueIndex]?.text || hl.text)}</span><span aria-hidden="true">↗</span>
            </button>
            <button type="button" class="article-hl-card-del" data-del-hl="${esc(hl.id)}" aria-label="删除此标注">删除</button>
          </div>
        </article>`).join("")}
    </section>` : "";
  const focusHtml = entries.size ? `
    <section class="article-focus-section" aria-label="重点词句">
      ${sortedHls.length ? `<h3 class="article-focus-heading">重点词句（${entries.size}）</h3>` : ""}
      ${[...entries.values()].map(({ note, cue }) => `
        <article class="article-focus-entry">
          ${noteHtml(note, cue.i)}
          <button type="button" class="article-focus-source" data-focus-cue="${cue.i}">
            <span>第 ${cue.i + 1} 句</span><span>${esc(cue.text)}</span><span aria-hidden="true">↗</span>
          </button>
        </article>`).join("")}
    </section>` : "";
  $("#focusList").innerHTML = (hlHtml || focusHtml) ? `${hlHtml}${focusHtml}` : '<p class="article-empty">本篇暂无标注词句。</p>';
}
function goToSentence(index, updateHash = false) {
  if (!cues[index]) return;
  if (pagedOn) {
    const targetPage = findPageForSentence(index);
    if (targetPage >= 0 && targetPage !== currentPage) {
      currentPage = targetPage;
      render();
    }
  }
  const sentence = document.getElementById(`s${index}`);
  if (!sentence) return;
  selectedIndex = index;
  if (updateHash) history.replaceState(null, "", `#s${index}`);
  sentence.scrollIntoView({ block: "center", behavior: "smooth" });
  sentence.classList.remove("flash");
  void sentence.offsetWidth;
  sentence.classList.add("flash");
  if (updateHash) sentence.focus({ preventScroll: true });
  setTimeout(() => sentence.classList.remove("flash"), 1500);
}
function readLessonEngine() {
  const engine = localStorage.getItem("lessonEngine");
  return engine === "local" || engine === "api" ? engine : "";
}
function lessonWordIndex(cue, word) {
  const words = [...cue.text.matchAll(WORD_RE)];
  return words.findIndex(match => match[0].toLowerCase() === String(word).toLowerCase());
}
function lessonHtml(lesson, cue) {
  const structure = (lesson.structure || []).map(item => `<li><span>${esc(item.segment)}</span><small>${esc(item.role)}</small></li>`).join("");
  const words = (lesson.vocabulary || []).map(item => {
    const index = lessonWordIndex(cue, item.word);
    return `<li><div><button type="button" class="article-lesson-word" data-lesson-word data-w="${esc(item.word)}"${index >= 0 ? ` data-k="${index}"` : ""}>${esc(item.word)}</button>${item.pos ? ` ${posTagHtml(item.pos)}` : ""}<p>${esc(item.meaning || "")}</p></div></li>`;
  }).join("");
  lessonNotes = new Map((lesson.expressions || []).map(item => {
    const note = { type: "phrase", en: item.phrase, zh: item.explanation || "" };
    return [saveKey(note), note];
  }));
  const expressions = (lesson.expressions || []).map(item => {
    const note = { type: "phrase", en: item.phrase, zh: item.explanation || "" };
    const saved = savedWords.has(note.en.toLowerCase());
    return `<li><div><strong>${esc(item.phrase)}</strong><p>${esc(item.explanation || "")}</p></div><button type="button" class="iconbtn${saved ? " saved" : ""}" data-save="${esc(saveKey(note))}" data-cue="${cue.i}" aria-label="${saved ? "取消收藏" : "收藏"} ${esc(item.phrase)}">${starSvg(saved)}</button></li>`;
  }).join("");
  return `<div class="article-lesson-sentence"><span>第 ${cue.i + 1} 句</span><p lang="en">${esc(cue.text)}</p>${cue.zh ? `<p>${esc(cue.zh)}</p>` : ""}</div>
    <div class="article-lesson-group"><h3>句子结构</h3>${structure ? `<ul class="article-structure">${structure}</ul>` : '<p class="article-lesson-empty">暂无结构解析。</p>'}</div>
    <div class="article-lesson-group"><h3>重点词语</h3>${words ? `<ul class="article-lesson-list">${words}</ul>` : '<p class="article-lesson-empty">暂无重点词语。</p>'}</div>
    <div class="article-lesson-group"><h3>重点搭配</h3>${expressions ? `<ul class="article-lesson-list">${expressions}</ul>` : '<p class="article-lesson-empty">暂无重点搭配。</p>'}</div>`;
}
function displayLesson(result, cue, engine, fromMemory = false) {
  $("#lessonCards").innerHTML = lessonHtml(result, cue);
  $("#lessonEngine").value = engine || (result.source === "api" ? "api" : "local");
  $("#lessonStatus").textContent = `${result.source === "api" ? "AI 精讲" : "本地解析"}${fromMemory || result.cached ? " · 已缓存" : ""}`;
}
async function loadLesson(force = false) {
  const index = lessonIndex, cue = cues[index];
  if (!cue) return;
  const engine = readLessonEngine();
  const track = profileTrack(), key = `${index}:${engine || "auto"}:${track}:${cue.text}`;
  if (!force && lessonPendingKey === key) return;
  const request = ++lessonRequest;
  const cards = $("#lessonCards"), refresh = $("#lessonRefresh"), engineSelect = $("#lessonEngine");
  const cached = !force && lessonCache.get(key);
  if (cached) {
    lessonPendingKey = null;
    cards.removeAttribute("aria-busy");
    refresh.disabled = engineSelect.disabled = false;
    displayLesson(cached, cue, engine, true);
    return;
  }
  lessonPendingKey = key;
  refresh.disabled = engineSelect.disabled = true;
  $("#lessonStatus").textContent = "正在解析…";
  engineSelect.value = engine || "local";
  cards.setAttribute("aria-busy", "true");
  cards.innerHTML = `<div class="article-lesson-sentence"><span>第 ${index + 1} 句</span><p lang="en">${esc(cue.text)}</p></div><p class="article-empty">正在解析句子…</p>`;
  try {
    const result = await api("/api/sentence/analyze", {
      method: "POST",
      body: { articleId: id, index, text: cue.text, ...(force ? { force: true } : {}), ...(engine ? { engine } : {}) },
    });
    if (request !== lessonRequest) return;
    lessonCache.set(key, result);
    lessonCache.set(`${index}:${result.source === "api" ? "api" : "local"}:${track}:${cue.text}`, result);
    displayLesson(result, cue, engine);
  } catch (error) {
    if (request !== lessonRequest) return;
    cards.innerHTML = `<div class="article-lesson-sentence"><span>第 ${index + 1} 句</span><p lang="en">${esc(cue.text)}</p></div><p class="article-lesson-error">${esc(error.message)}</p>`;
    $("#lessonStatus").textContent = "解析失败";
  } finally {
    if (request === lessonRequest) {
      lessonPendingKey = null;
      cards.removeAttribute("aria-busy");
      refresh.disabled = engineSelect.disabled = false;
    }
  }
}
function openLesson(index) {
  if (!cues[index]) return;
  lessonIndex = index;
  setTab("lesson");
  setPanel(true);
  hideToolbar();
  $("#tabLesson").focus({ preventScroll: true });
  loadLesson();
}
function phraseCue(cue, key, phrase) {
  const normalize = text => String(text || "").toLowerCase().replace(/\s*(?:\.{2,}|…)\s*/g, " ... ").trim();
  const noteKey = Object.keys(cue.notes || {}).find(item => normalize(cue.notes[item].en) === normalize(phrase));
  let spans = noteKey ? (cue.marks || []).filter(mark => mark.key === noteKey) : [];
  if (!spans.length && /(?:\.{2,}|…)/.test(phrase)) {
    let cursor = 0;
    spans = phrase.split(/\s*(?:\.{2,}|…)\s*/).filter(Boolean).map(part => {
      const text = cue.text.toLowerCase(), needle = part.toLowerCase();
      let start = text.indexOf(needle, cursor);
      while (start >= 0 && (/[a-z]/.test(text[start - 1] || "") || /[a-z]/.test(text[start + needle.length] || ""))) {
        start = text.indexOf(needle, start + 1);
      }
      if (start < 0) return null;
      cursor = start + part.length;
      return { s: start, e: cursor };
    });
    if (spans.some(span => !span)) spans = [];
  }
  return spans.length ? { ...cue, marks: [...(cue.marks || []), ...spans.map(span => ({ ...span, key }))] } : cue;
}
function updateSpeechUI() {
  document.querySelectorAll(".article-speaking").forEach(element => element.classList.remove("article-speaking"));
  if (speechIndex >= 0) document.getElementById(`s${speechIndex}`)?.classList.add("article-speaking");
  const icon = readingAll
    ? '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><rect x="3.5" y="3.5" width="9" height="9" rx="1.6"/></svg>'
    : '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M4.5 3.2a.7.7 0 0 1 1.06-.6l7.5 4.8a.7.7 0 0 1 0 1.2l-7.5 4.8a.7.7 0 0 1-1.06-.6z"/></svg>';
  const label = readingAll ? "停止朗读" : "朗读全文";
  const button = $("#readBtn");
  button.innerHTML = icon;
  button.setAttribute("aria-pressed", String(readingAll));
  button.setAttribute("aria-label", label);
  button.title = label;
}
function stopSpeech() {
  ++speechRun;
  readingAll = false;
  speechIndex = -1;
  if (utterance) utterance.onend = utterance.onerror = null;
  utterance = null;
  ttsAudio.onended = ttsAudio.onerror = null;
  ttsAudio.pause();
  if (window.speechSynthesis) speechSynthesis.cancel();
  updateSpeechUI();
}
async function playText(text, run, done) {
  let fellBack = false;
  const system = () => {
    if (run !== speechRun || fellBack) return;
    fellBack = true;
    ttsAudio.onended = ttsAudio.onerror = null;
    ttsAudio.pause();
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
      stopSpeech();
      toast("浏览器不支持语音朗读");
      return;
    }
    utterance = new SpeechSynthesisUtterance(text);
    const voice = pickVoice();
    if (voice) utterance.voice = voice;
    utterance.lang = voice?.lang || (VOICE_ACCENTS[readPreference("voice")] || VOICE_ACCENTS.uk).lang;
    utterance.rate = .95;
    utterance.onend = () => { if (run === speechRun) { utterance = null; done(); } };
    utterance.onerror = () => { if (run === speechRun) { stopSpeech(); toast("语音朗读失败"); } };
    speechSynthesis.speak(utterance);
  };
  if (!useNeural()) { system(); return; }
  const state = await neuralState();
  if (run !== speechRun) return;
  if (state.status !== "ready") {
    if (state.status === "missing") {
      ttsState = { status: "downloading" };
      api("/api/tts/download", { method: "POST" }).catch(() => {});
      toast("正在下载神经语音（约 165 MB），下载好之前先用系统语音");
    } else toast("神经语音不可用，已使用系统语音");
    system();
    return;
  }
  ttsAudio.src = speechUrl(text, .95);
  ttsAudio.onended = () => { if (run === speechRun && !fellBack) done(); };
  ttsAudio.onerror = system;
  try { await ttsAudio.play(); } catch { system(); }
}
function speakSentence(index, continuous = false) {
  stopSpeech();
  const run = speechRun;
  readingAll = continuous;
  const next = current => {
    if (run !== speechRun) return;
    if (!cues[current]) { stopSpeech(); return; }
    speechIndex = current;
    if (pagedOn) {
      const targetPage = findPageForSentence(current);
      if (targetPage >= 0 && targetPage !== currentPage) {
        currentPage = targetPage;
        render();
        scrollToPaperTop();
      }
    }
    updateSpeechUI();
    playText(cues[current].text, run, () => continuous ? next(current + 1) : stopSpeech());
  };
  next(index);
}
function speakWord(text) {
  stopSpeech();
  const run = speechRun;
  playText(text, run, () => { if (run === speechRun) stopSpeech(); });
}
function updateProgress() {
  if (pagedOn && pageReady && pages.length > 0) {
    const pct = Math.min(100, Math.max(0, ((currentPage + 1) / pages.length) * 100));
    $("#readingProgress").style.width = `${pct}%`;
    return;
  }
  const max = document.documentElement.scrollHeight - innerHeight;
  $("#readingProgress").style.width = `${max > 0 ? Math.min(100, Math.max(0, scrollY / max * 100)) : 0}%`;
}

async function saveChapterProgress(completed = false) {
  if (completed && chapterCompleted) return true;
  if (completed && chapterSaving) return false;
  if (completed) chapterSaving = true;
  try {
    await api(`/api/reading/${encodeURIComponent(id)}/progress`, { method: "POST", body: { completed } });
    if (completed && data?.section === "classic") {
      await api(`/api/classics/${encodeURIComponent(data.bookId)}/progress`, { method: "POST", body: {
        last_chapter_index: data.chapterIndex, last_sentence_index: progressSentence, completed_chapter: data.chapterIndex
      } });
    }
    if (completed) {
      chapterCompleted = true;
      const button = $("#chapterComplete");
      if (button) { button.textContent = "本章已读"; button.disabled = true; }
    }
    return true;
  } catch (error) { toast(error.message); return false; }
  finally { if (completed) chapterSaving = false; }
}

function queueBookProgress(index) {
  if (!progressReady || !Number.isInteger(index) || index < 0) return;
  progressSentence = index;
  clearTimeout(progressTimer);
  progressTimer = setTimeout(() => {
    api(`/api/classics/${encodeURIComponent(data.bookId)}/progress`, { method: "POST", body: {
      last_chapter_index: data.chapterIndex, last_sentence_index: progressSentence
    } }).catch(error => toast(`保存阅读位置失败：${error.message}`));
  }, 2000);
}

function beaconBookProgress() {
  if (!progressReady || !data?.bookId || !navigator.sendBeacon) return;
  clearTimeout(progressTimer);
  const body = JSON.stringify({ last_chapter_index: data.chapterIndex, last_sentence_index: progressSentence });
  navigator.sendBeacon(`/api/classics/${encodeURIComponent(data.bookId)}/progress`, new Blob([body], { type: "application/json" }));
}
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") beaconBookProgress(); });

async function openNeighbor(button) {
  if (button.disabled) return;
  button.disabled = true;
  try {
    const out = await api("/api/classics/open", { method: "POST", body: {
      bookId: data.bookId, chapterIndex: Number(button.dataset.chapter)
    } });
    let aid = out.articleId;
    if (!aid) {
      const job = await waitForJob(out.job.id, { onUpdate: current => {
        $("#chapterStatus").textContent = `${current.stageLabel} ${Math.round(current.percent || 0)}%`;
      } });
      aid = job.videoId;
    }
    location.href = `/reading/${encodeURIComponent(aid)}`;
  } catch (error) {
    $("#chapterStatus").textContent = error.message;
    button.disabled = false;
  }
}

function formatTocPageLabel(chapter) {
  if (!chapter?.pageStart) return "";
  const range = chapter.pageEnd && chapter.pageEnd !== chapter.pageStart
    ? `${chapter.pageStart}–${chapter.pageEnd}`
    : chapter.pageStart;
  return chapter.pageSource === "estimated" ? `约 P.${range}` : `P.${range}`;
}

async function setupChapterNavigation() {
  if (data.section !== "classic") return;
  const back = $("#readingBack");
  back.href = `/reading?book=${encodeURIComponent(data.bookId)}`;
  back.textContent = "← 返回目录";
  const [chapters, progress] = await Promise.all([
    api(`/api/classics/${encodeURIComponent(data.bookId)}/chapters`),
    api(`/api/classics/${encodeURIComponent(data.bookId)}/progress`).catch(() => null)
  ]);
  if (!Array.isArray(chapters)) return;
  bookChapters = chapters;
  bookProgress = progress;
  const index = chapters.findIndex(chapter => chapter.chapterIndex === data.chapterIndex);
  if (index < 0) return;
  chapterCompleted = !!chapters[index].completedAt || !!progress?.completed_chapters?.includes(data.chapterIndex);
  const { visible, current: currentCh, previous, next } = chapterNavNeighbors();
  $("#chapterDrawerBtn").hidden = false;
  const bodyChapters = visible.filter(chapter => (chapter.section || "body") === "body");
  const doneBodyCount = bodyChapters.filter(
    chapter => chapter.completedAt || progress?.completed_chapters?.includes(chapter.chapterIndex)
  ).length;
  $("#chapterDrawerMeta").textContent = `正文已读 ${doneBodyCount} / ${bodyChapters.length} 章`;
  $("#chapterDrawerProgress").style.width = `${bodyChapters.length ? doneBodyCount / bodyChapters.length * 100 : 0}%`;

  const groups = [
    ["frontmatter", "前言", visible.filter(ch => (ch.section || "body") === "frontmatter")],
    ["body", "正文", visible.filter(ch => (ch.section || "body") === "body")],
    ["backmatter", "附录与后记", visible.filter(ch => (ch.section || "body") === "backmatter")],
  ].filter(([, , list]) => list.length > 0);
  const showGroupHeaders = groups.some(([key]) => key !== "body");

  let bodyPos = 0;
  $("#chapterDrawerList").innerHTML = groups.map(([key, label, list]) => {
    const header = showGroupHeaders ? `<div class="article-toc-group">${esc(label)}</div>` : "";
    const rows = list.map(chapter => {
      const current = chapter.chapterIndex === data.chapterIndex;
      const completed = !!chapter.completedAt || !!progress?.completed_chapters?.includes(chapter.chapterIndex);
      const state = completed ? `<span class="article-toc-state is-done">${iconSvg("check")}已读</span>` : current ? `<span class="article-toc-state">在读</span>` : "";
      const subParts = [];
      if (chapter.wordCount) subParts.push(`${Number(chapter.wordCount).toLocaleString("zh-CN")} 词`);
      const pageTxt = formatTocPageLabel(chapter);
      if (pageTxt) subParts.push(pageTxt);
      const subHtml = subParts.length ? `<small>${esc(subParts.join(" · "))}</small>` : "";
      const idxLabel = key === "frontmatter" ? "前" : key === "backmatter" ? "附" : String(chapter.bodyIndex || (++bodyPos)).padStart(2, "0");
      const title = chapter.displayTitle || chapter.title;
      return `<button type="button" class="article-toc-row${current ? " current" : ""}" data-chapter="${chapter.chapterIndex}" ${current ? 'aria-current="page"' : ""}><span class="article-toc-index">${idxLabel}</span><span class="article-toc-title">${esc(title)}${subHtml}</span>${state}</button>`;
    }).join("");
    return header + rows;
  }).join("");

  const crossToBody = currentCh && (currentCh.section || "body") === "frontmatter" && next && (next.section || "body") === "body";
  const nextLabel = crossToBody ? `进入正文第 ${next.bodyIndex || 1} 章 →` : "下一章 →";
  $("#summaryComplete").textContent = crossToBody
    ? `标记已读并进入正文第 ${next.bodyIndex || 1} 章`
    : next
      ? "标记本章已读并进入下一章"
      : "标记本章已读";
  $("#chapterNav").innerHTML = `
    <div class="chapter-navigation-actions">
      <button class="btn" type="button" data-chapter="${previous ? previous.chapterIndex : ""}" ${previous ? "" : "disabled"}>← 上一章</button>
      <button class="btn" type="button" id="chapterComplete" ${chapterCompleted ? "disabled" : ""}>${chapterCompleted ? "本章已读" : "标记本章已读"}</button>
      <button class="btn" type="button" data-chapter="${next ? next.chapterIndex : ""}" ${next ? "" : "disabled"}>${nextLabel}</button>
    </div>
    <span id="chapterStatus" class="muted" role="status"></span>`;
  updatePager();
  updatePageExtras();
  $("#chapterNav").addEventListener("click", event => {
    const chapter = event.target.closest("[data-chapter]");
    if (chapter) openNeighbor(chapter);
    if (event.target.closest("#chapterComplete")) saveChapterProgress(true);
  });
  await saveChapterProgress();
  if (progress?.last_chapter_index === data.chapterIndex && progress.last_sentence_index > 0 && !location.hash) {
    progressSentence = Math.min(progress.last_sentence_index, cues.length - 1);
    goToSentence(progressSentence);
  }
  progressReady = !!progress;
  if (progressReady) queueBookProgress(progressSentence);
}

$("#chapterDrawerBtn").onclick = () => {
  const drawer = $("#chapterDrawer");
  drawer.showModal();
  const list = $("#chapterDrawerList"), current = list.querySelector('[aria-current="page"]');
  if (current) list.scrollTop = current.offsetTop - (list.clientHeight - current.offsetHeight) / 2;
};
$("#chapterDrawerList").addEventListener("click", event => {
  const button = event.target.closest("[data-chapter]");
  if (button && Number(button.dataset.chapter) !== data.chapterIndex) openNeighbor(button);
});
$("#chapterDrawer").addEventListener("click", event => {
  if (event.target === event.currentTarget || event.target.closest("[data-close-drawer]")) event.currentTarget.close();
});
$("#bilingualMode").onclick = () => { setZh(true); setPanel(false); };
$("#sentenceMode").onclick = () => { setPanel(true); $("#tabLesson").focus(); };

function setZh(on) {
  const anchorIndex = pagedOn ? pages[currentPage]?.[0]?.cues?.[0]?.i : undefined;
  if (on && !zhOn) hiddenBilingualSentences.clear();
  zhOn = on;
  storeFlag("readingZh", on);
  render(anchorIndex);
}
function updateMarksUI() {
  const btn = $("#marksBtn");
  if (!btn) return;
  btn.setAttribute("aria-pressed", String(marksOn));
  btn.setAttribute("aria-label", marksOn ? "标注：开启" : "标注：关闭");
  btn.title = marksOn ? "标注模式已开启（可划词标注；快捷键 M）" : "标注模式已关闭（纯阅读模式，保留已保存标注；快捷键 M）";
  const stateEl = $("#marksBtnState");
  if (stateEl) stateEl.textContent = marksOn ? "开启" : "关闭";
}
function setMarksOn(on, persist = true) {
  const enabled = Boolean(on);
  marksOn = enabled;
  if (persist) storeFlag("readingMarks", enabled);
  if (!enabled) { hideHighlightToolbar(true); hlDragActive = false; suppressBodyHlClick = false; }
  updateMarksUI();
  render(pagedOn ? pages[currentPage]?.[0]?.cues?.[0]?.i : undefined);
}
$("#englishBtn").onclick = () => setZh(false);
$("#bilingualBtn").onclick = () => setZh(true);
$("#marksBtn").onclick = () => setMarksOn(!marksOn);
$("#csModeBtn").setAttribute("aria-pressed", String(connectedSpeechOn));
$("#csModeBtn").onclick = () => setConnectedSpeechMode(!connectedSpeechOn);
$("#sentConnectedSpeech").onclick = event => {
  event.stopPropagation();
  if (connectedSpeechOn || toolbarIndex < 0) return;
  if (connectedSpeechSentences.has(toolbarIndex)) connectedSpeechSentences.delete(toolbarIndex);
  else connectedSpeechSentences.add(toolbarIndex);
  refreshConnectedSpeechLayout();
};
$("#readBtn").onclick = () => readingAll ? stopSpeech() : speakSentence(selectedIndex >= 0 ? selectedIndex : (pagedOn ? (pages[currentPage]?.[0]?.cues?.[0]?.i ?? 0) : 0), true);
$("#sizeDown").onclick = () => setSize(Number(readPreference("textSize")) - .1);
$("#sizeUp").onclick = () => setSize(Number(readPreference("textSize")) + .1);
$("#eyeCareBtn").onclick = () => setEyeCare(document.body.dataset.eyecare !== "1");
$("#pageModeBtn")?.addEventListener("click", () => setPagedMode(!pagedOn));
$("#pagePrev")?.addEventListener("click", () => setPage(currentPage - 1));
$("#pageNext")?.addEventListener("click", () => setPage(currentPage + 1));
$("#pageEdgePrev")?.addEventListener("click", () => setPage(currentPage - 1));
$("#pageEdgeNext")?.addEventListener("click", () => setPage(currentPage + 1));
$("#pageSelect")?.addEventListener("change", event => setPage(Number(event.target.value)));
$("#body")?.addEventListener("animationend", event => {
  if (event.animationName === "page-turn-next" || event.animationName === "page-turn-prev") {
    event.currentTarget.classList.remove("turn-next", "turn-prev");
  }
});
$("#pageChapterHint")?.addEventListener("click", () => {
  const nav = $("#chapterNav");
  if (!nav) return;
  nav.scrollIntoView({ behavior: "smooth", block: "center" });
  const nextBtn = nav.querySelectorAll("[data-chapter]")[1];
  nextBtn?.focus({ preventScroll: true });
});
$("#panelBtn").onclick = () => setPanel($("#companion").hidden);
$("#panelClose").onclick = () => { setPanel(false); $("#panelBtn").focus(); };
$("#panelBackdrop").onclick = () => { setPanel(false); $("#panelBtn").focus(); };
$("#moreBtn").onclick = () => {
  const menu = $("#moreMenu");
  menu.hidden = !menu.hidden;
  $("#moreBtn").setAttribute("aria-expanded", String(!menu.hidden));
};
$("#tabLesson").onclick = () => setTab("lesson");
$("#tabFocus").onclick = () => setTab("focus");
$(".article-tabs").onkeydown = event => {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const lesson = event.key === "Home" || (event.key !== "End" && event.target === $("#tabFocus"));
  setTab(lesson ? "lesson" : "focus", true);
};
$("#lessonEngine").onchange = event => {
  localStorage.setItem("lessonEngine", event.target.value);
  loadLesson();
};
$("#lessonRefresh").onclick = () => loadLesson(true);
$("#sentTranslate").onclick = () => {
  const index = toolbarIndex;
  const sentence = document.getElementById(`s${index}`);
  if (!sentence || !cues[index]) return;
  if (zhOn) {
    if (hiddenBilingualSentences.has(index)) hiddenBilingualSentences.delete(index); else hiddenBilingualSentences.add(index);
    updateSentenceDom(index);
  } else {
    if (translatedSentences.has(index)) translatedSentences.delete(index); else translatedSentences.add(index);
    sentence.querySelector(".article-sent-translation").hidden = !translatedSentences.has(index);
  }
  updateToolbar();
  positionToolbar();
};
$("#sentSpeak").onclick = () => { const index = toolbarIndex; speakSentence(index); };
$("#sentAnalyze").onclick = () => openLesson(toolbarIndex);
$("#sentSave").onclick = async event => {
  const index = toolbarIndex, cue = cues[index];
  if (!cue) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await toggleSentence(button, { text: cue.text, zh: cue.zh || "", articleId: id, sentenceIndex: cue.i, title: data.displayTitle || data.title });
    if (summaryData) loadSummary();
  }
  finally {
    button.disabled = false;
    cues.forEach((item, current) => { if (item.text === cue.text) refreshSentenceSaved(current); });
    updateToolbar();
  }
};
$("#body").addEventListener("pointerover", event => {
  if (event.pointerType === "touch" || !$("#highlightToolbar")?.hidden || hlDragActive) return;
  const sentence = event.target.closest(".sent");
  if (!sentence) return;
  if (!$("#sentToolbar").hidden && $("#sentToolbar").classList.contains("article-toolbar-side")
      && Number(sentence.dataset.i) !== toolbarIndex) {
    clearTimeout(toolbarSwitchTimer);
    toolbarSwitchTimer = setTimeout(() => showToolbar(sentence), 150);
  } else showToolbar(sentence);
});
$("#body").addEventListener("pointerout", event => {
  if (!event.relatedTarget?.closest?.(".sent, #sentToolbar")) {
    clearTimeout(toolbarSwitchTimer);
    scheduleHideToolbar();
  }
});
$("#body").addEventListener("pointerdown", event => {
  if (event.button === 0 && !event.target.closest("#bookPager, #sentToolbar, #highlightToolbar, button, a, input, select")) {
    hlDragActive = true;
  }
});
$("#body").addEventListener("pointerup", event => {
  if (event.pointerType !== "touch") return;
  if (marksOn && window.getSelection()?.toString().trim()) return;
  const sentence = event.target.closest(".sent");
  if (sentence) { selectedIndex = Number(sentence.dataset.i); showToolbar(sentence); }
});
$("#body").addEventListener("focusin", event => {
  const sentence = event.target.closest(".sent");
  if (sentence) { selectedIndex = Number(sentence.dataset.i); showToolbar(sentence); }
});
$("#body").addEventListener("focusout", scheduleHideToolbar);
$("#body").addEventListener("keydown", event => {
  const sentence = event.target.closest(".sent");
  if (!sentence) return;
  const word = event.target.closest(".w[data-w], mark[data-key]");
  if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
    const words = sentenceWordTargets(sentence);
    if (!words.length) return;
    const step = event.key === "ArrowRight" ? 1 : -1;
    const index = word ? words.indexOf(word) + step : step > 0 ? 0 : words.length - 1;
    if (index >= 0 && index < words.length) {
      event.preventDefault();
      words[index].focus({ preventScroll: true });
    }
  } else if (["Enter", " "].includes(event.key)) {
    event.preventDefault();
    if (word) {
      stopSpeech();
      const target = word.classList.contains("w") ? word.querySelector("mark[data-key]") || word : word;
      showWordCard(target, cues[Number(sentence.dataset.i)]).catch(error => toast(error.message));
    } else {
      showToolbar(sentence);
      $("#sentTranslate").focus();
    }
  }
});
$("#sentToolbar").addEventListener("click", () => {
  if (toolbarIndex >= 0) selectedIndex = toolbarIndex;
}, true);
$("#sentToolbar").addEventListener("pointerenter", () => { clearTimeout(toolbarTimer); clearTimeout(toolbarSwitchTimer); });
$("#sentToolbar").addEventListener("pointerleave", scheduleHideToolbar);
$("#sentToolbar").addEventListener("focusout", scheduleHideToolbar);
$("#body").addEventListener("click", event => {
  if (window.getSelection()?.toString().trim() || suppressBodyHlClick) return;
  const sentence = event.target.closest(".sent");
  if (sentence) selectedIndex = Number(sentence.dataset.i);
  const hlMark = marksOn ? event.target.closest("mark.user-hl") : null;
  if (hlMark) {
    const hl = highlights.find(item => item.id === hlMark.dataset.hlId);
    if (hl) {
      closeWordCard();
      openHighlightEditor(hl);
      return;
    }
  }
  const word = event.target.closest("mark[data-key], .w[data-w]");
  if (!word) return;
  const cue = cues[Number(word.closest(".sent")?.dataset.i)];
  if (!cue) return;
  stopSpeech();
  showWordCard(word, cue).catch(error => toast(error.message));
});
$("#companion").addEventListener("click", event => {
  const delBtn = event.target.closest("[data-del-hl]");
  if (delBtn) {
    deleteHighlightsByIds([delBtn.dataset.delHl]);
    return;
  }
  const word = event.target.closest("[data-lesson-word]");
  if (word && cues[lessonIndex]) {
    stopSpeech();
    showWordCard(word, cues[lessonIndex]).catch(error => toast(error.message));
    return;
  }
  const sourceButton = event.target.closest("[data-focus-cue]");
  if (sourceButton) {
    if (!widePanel.matches) setPanel(false);
    goToSentence(Number(sourceButton.dataset.focusCue), true);
  }
});
function clearWindowSelection() {
  try { window.getSelection()?.removeAllRanges(); } catch {}
}
function extractSelectionSegments(range) {
  if (!range || range.collapsed) return [];
  const bodyEl = $("#body");
  if (!bodyEl || !range.intersectsNode(bodyEl)) return [];
  const segments = [];
  for (const sentence of $$(".sent", bodyEl)) {
    const cueIndex = Number(sentence.dataset.i);
    const cue = cues[cueIndex];
    const sentEn = $(".sent-en", sentence);
    if (!cue || !sentEn || !range.intersectsNode(sentEn)) continue;
    const isInterlinear = sentEn.classList.contains("interlinear");
    const walker = document.createTreeWalker(sentEn, NodeFilter.SHOW_TEXT, {
      acceptNode: node => node.parentElement?.closest(".ic-zh, .cs-ipa") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    let cursor = 0, minStart = Infinity, maxEnd = -1;
    let lastAnchorEl = null, anchorOffset = 0;
    let textNode;
    while ((textNode = walker.nextNode())) {
      const len = textNode.nodeValue.length;
      let nodeBase = cursor;
      if (isInterlinear) {
        const anchorEl = textNode.parentElement?.closest("[data-s]");
        if (anchorEl) {
          if (anchorEl !== lastAnchorEl) {
            lastAnchorEl = anchorEl;
            anchorOffset = 0;
          }
          nodeBase = Number(anchorEl.dataset.s) + anchorOffset;
          anchorOffset += len;
        }
      }
      cursor += len;
      if (!len) continue;
      const nodeRange = document.createRange();
      nodeRange.selectNodeContents(textNode);
      if (range.compareBoundaryPoints(Range.END_TO_START, nodeRange) >= 0) continue;
      if (range.compareBoundaryPoints(Range.START_TO_END, nodeRange) <= 0) break;
      const localStart = range.compareBoundaryPoints(Range.START_TO_START, nodeRange) <= 0 ? 0 : range.startOffset;
      const localEnd = range.compareBoundaryPoints(Range.END_TO_END, nodeRange) >= 0 ? len : range.endOffset;
      if (localEnd > localStart) {
        minStart = Math.min(minStart, nodeBase + localStart);
        maxEnd = Math.max(maxEnd, nodeBase + localEnd);
      }
    }
    if (maxEnd > minStart) {
      let start = Math.max(0, minStart), end = Math.min(cue.text.length, maxEnd);
      while (start < end && /\s/.test(cue.text[start])) start++;
      while (end > start && /\s/.test(cue.text[end - 1])) end--;
      if (end > start) {
        segments.push({ cueIndex, start, end, text: cue.text.slice(start, end) });
      }
    }
  }
  return segments;
}
function getHlAnchorRect() {
  if (!hlToolbarState) return null;
  if (hlToolbarState.mode === "edit" && hlToolbarState.ids?.length) {
    const rects = hlToolbarState.ids.flatMap(hlId =>
      $$(`#body mark.user-hl[data-hl-id="${CSS.escape(hlId)}"]`).map(el => el.getBoundingClientRect())
    ).filter(r => r.width > 0 || r.height > 0);
    if (!rects.length) return null;
    return {
      left: Math.min(...rects.map(r => r.left)),
      top: Math.min(...rects.map(r => r.top)),
      right: Math.max(...rects.map(r => r.right)),
      bottom: Math.max(...rects.map(r => r.bottom)),
      get width() { return this.right - this.left; },
      get height() { return this.bottom - this.top; },
    };
  }
  if (hlToolbarState.range) {
    const rect = hlToolbarState.range.getBoundingClientRect();
    if (rect.width > 0 || rect.height > 0) return rect;
    const first = hlToolbarState.range.getClientRects()[0];
    if (first) return first;
  }
  return hlToolbarState.rect || null;
}
function isAnchorOutOfView(rect) {
  if (!rect) return true;
  if (rect.bottom <= 0 || rect.top >= innerHeight) return true;
  if (pagedOn) {
    const bodyRect = $("#body")?.getBoundingClientRect();
    if (bodyRect && (rect.bottom <= Math.max(0, bodyRect.top) || rect.top >= Math.min(innerHeight, bodyRect.bottom))) return true;
  }
  return false;
}
function positionHighlightToolbar() {
  const toolbar = $("#highlightToolbar");
  if (!toolbar || toolbar.hidden || !hlToolbarState) return;
  const rect = getHlAnchorRect();
  if (!rect || isAnchorOutOfView(rect)) {
    hideHighlightToolbar(true);
    return;
  }
  const width = toolbar.offsetWidth, height = toolbar.offsetHeight;
  const left = Math.max(8, Math.min(rect.left + rect.width / 2 - width / 2, innerWidth - width - 8));
  const preferTop = rect.top >= height + 16;
  const top = preferTop ? rect.top - height - 8 : rect.bottom + 8;
  toolbar.style.left = `${left}px`;
  toolbar.style.top = `${Math.max(8, Math.min(top, innerHeight - height - 8))}px`;
}
function syncHighlightToolbarUI() {
  const toolbar = $("#highlightToolbar");
  if (!toolbar || !hlToolbarState) return;
  const activeColor = hlToolbarState.color || "";
  for (const btn of $$(".article-hl-swatch", toolbar)) {
    btn.setAttribute("aria-pressed", String(btn.dataset.hlColor === activeColor));
  }
  const isEdit = hlToolbarState.mode === "edit";
  $("#hlDeleteBtn").hidden = !isEdit;
  const noteOpen = Boolean(hlToolbarState.noteOpen);
  $("#hlNoteRow").hidden = !noteOpen;
  $("#hlNoteToggle").setAttribute("aria-expanded", String(noteOpen));
}
function hideHighlightToolbar(clearSel = false) {
  const toolbar = $("#highlightToolbar");
  if (toolbar) toolbar.hidden = true;
  hlToolbarState = null;
  if (clearSel) clearWindowSelection();
}
function showHighlightToolbar(state) {
  hideToolbar();
  closeWordCard();
  hlToolbarState = state;
  const toolbar = $("#highlightToolbar");
  if (!toolbar) return;
  $("#hlNoteInput").value = state.note || "";
  toolbar.hidden = false;
  syncHighlightToolbarUI();
  positionHighlightToolbar();
}
function openHighlightEditor(hl) {
  showHighlightToolbar({
    mode: "edit",
    ids: [hl.id],
    color: hl.color || "yellow",
    note: hl.note || "",
    noteOpen: Boolean(hl.note),
    text: hl.text,
  });
}
async function applyHighlightColor(color) {
  if (!hlToolbarState) return;
  if (hlToolbarState.mode === "selection") {
    const segments = hlToolbarState.segments || [];
    if (!segments.length) return;
    const noteText = $("#hlNoteInput").value.trim();
    const created = [];
    try {
      for (let i = 0; i < segments.length; i++) {
        const seg = segments[i];
        const saved = await api(`/api/reading/${encodeURIComponent(id)}/highlights`, {
          method: "POST",
          body: { cueIndex: seg.cueIndex, start: seg.start, end: seg.end, text: seg.text, color, note: i === 0 ? noteText : "" },
        });
        created.push(saved);
      }
    } catch (error) {
      toast(error.message);
      return;
    }
    highlights.push(...created);
    rebuildHighlightIndex();
    for (const seg of segments) updateSentenceDom(seg.cueIndex);
    renderFocusList();
    clearWindowSelection();
    hlToolbarState = {
      mode: "edit",
      ids: created.map(item => item.id),
      color,
      note: noteText,
      noteOpen: Boolean(hlToolbarState.noteOpen || noteText),
      text: segments.map(s => s.text).join(" "),
    };
    syncHighlightToolbarUI();
    positionHighlightToolbar();
    return;
  }
  const targetIds = hlToolbarState.ids || [];
  if (!targetIds.length || hlToolbarState.color === color) return;
  const updatedCues = new Set();
  try {
    for (const hlId of targetIds) {
      const updated = await api(`/api/reading/${encodeURIComponent(id)}/highlights`, {
        method: "POST",
        body: { id: hlId, color },
      });
      const idx = highlights.findIndex(item => item.id === hlId);
      if (idx >= 0) {
        highlights[idx] = updated;
        updatedCues.add(updated.cueIndex);
      }
    }
  } catch (error) {
    toast(error.message);
    return;
  }
  rebuildHighlightIndex();
  for (const cueIndex of updatedCues) updateSentenceDom(cueIndex);
  renderFocusList();
  hlToolbarState.color = color;
  syncHighlightToolbarUI();
  positionHighlightToolbar();
}
async function saveHighlightNote() {
  if (!hlToolbarState) return;
  const note = $("#hlNoteInput").value.trim();
  if (hlToolbarState.mode === "selection") {
    await applyHighlightColor(hlToolbarState.color || "yellow");
    toast(note ? "标注与笔记已保存" : "已添加标注");
    return;
  }
  const primaryId = hlToolbarState.ids?.[0];
  if (!primaryId) return;
  try {
    const updated = await api(`/api/reading/${encodeURIComponent(id)}/highlights`, {
      method: "POST",
      body: { id: primaryId, note },
    });
    const idx = highlights.findIndex(item => item.id === primaryId);
    if (idx >= 0) highlights[idx] = updated;
    rebuildHighlightIndex();
    updateSentenceDom(updated.cueIndex);
    renderFocusList();
    hlToolbarState.note = updated.note || "";
    syncHighlightToolbarUI();
    positionHighlightToolbar();
    toast(note ? "笔记已保存" : "笔记已清空");
  } catch (error) {
    toast(error.message);
  }
}
async function deleteHighlightsByIds(hlIds) {
  const ids = (hlIds || []).filter(Boolean);
  if (!ids.length) return;
  const touchedCues = new Set();
  try {
    for (const hlId of ids) {
      await api(`/api/reading/${encodeURIComponent(id)}/highlights/${encodeURIComponent(hlId)}`, { method: "DELETE" });
      const existing = highlights.find(item => item.id === hlId);
      if (existing) touchedCues.add(existing.cueIndex);
    }
  } catch (error) {
    toast(error.message);
    return;
  }
  const removed = new Set(ids);
  highlights = highlights.filter(item => !removed.has(item.id));
  rebuildHighlightIndex();
  for (const cueIndex of touchedCues) updateSentenceDom(cueIndex);
  renderFocusList();
  if (hlToolbarState?.ids?.some(item => removed.has(item))) hideHighlightToolbar(true);
  toast("已移除标注");
}
async function copyHighlightText() {
  const text = hlToolbarState?.text || window.getSelection()?.toString().trim() || "";
  if (!text) return;
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
    else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.cssText = "position:fixed;left:-9999px;";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast("已复制");
  } catch {
    toast("复制失败");
  }
}
$("#highlightToolbar")?.addEventListener("click", event => {
  const swatch = event.target.closest(".article-hl-swatch");
  if (swatch) { applyHighlightColor(swatch.dataset.hlColor); return; }
  if (event.target.closest("#hlNoteToggle")) {
    if (!hlToolbarState) return;
    hlToolbarState.noteOpen = !hlToolbarState.noteOpen;
    syncHighlightToolbarUI();
    positionHighlightToolbar();
    if (hlToolbarState.noteOpen) $("#hlNoteInput").focus();
    return;
  }
  if (event.target.closest("#hlCopyBtn")) { copyHighlightText(); return; }
  if (event.target.closest("#hlDeleteBtn")) { deleteHighlightsByIds(hlToolbarState?.ids); return; }
  if (event.target.closest("#hlNoteSave")) { saveHighlightNote(); }
});
$("#hlNoteInput")?.addEventListener("keydown", event => {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "Enter") {
    event.preventDefault();
    saveHighlightNote();
  }
});
document.addEventListener("pointerup", () => {
  if (!hlDragActive) return;
  hlDragActive = false;
  if (!marksOn) return;
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed || !sel.rangeCount || !sel.toString().trim()) return;
  const range = sel.getRangeAt(0);
  const segments = extractSelectionSegments(range);
  if (!segments.length) return;
  suppressBodyHlClick = true;
  suppressNextHlCloseClick = true;
  setTimeout(() => { suppressNextHlCloseClick = false; suppressBodyHlClick = false; }, 0);
  showHighlightToolbar({
    mode: "selection",
    segments,
    range: range.cloneRange(),
    rect: range.getBoundingClientRect(),
    color: "",
    note: "",
    noteOpen: false,
    text: segments.map(s => s.text).join(" "),
  });
});
document.addEventListener("click", event => {
  if (suppressNextHlCloseClick) {
    suppressNextHlCloseClick = false;
    return;
  }
  const target = event.target.closest("[data-speak], [data-save]");
  if (target?.dataset.speak) { speakWord(target.dataset.speak); return; }
  if (target?.dataset.save) {
    const cue = cues[Number(target.dataset.cue)];
    if (!cue) return;
    const entry = $("#lessonPanel").contains(target) ? lessonNotes.get(target.dataset.save) : null;
    const context = entry?.type === "phrase" ? phraseCue(cue, target.dataset.save, entry.en) : cue;
    toggleSaved(target, context, { articleId: id, sentenceIndex: cue.i }, entry)
      .then(() => { if (summaryData) loadSummary(); }).catch(error => toast(error.message));
    return;
  }
  if (!event.target.closest("#pop, mark[data-key], .w[data-w], [data-lesson-word]")) closeWordCard();
  if (!event.target.closest("#highlightToolbar") && !(marksOn && event.target.closest("#body mark.user-hl"))) {
    if (!$("#highlightToolbar")?.hidden) hideHighlightToolbar(true);
  }
  if (!event.target.closest(".article-more")) {
    $("#moreMenu").hidden = true;
    $("#moreBtn").setAttribute("aria-expanded", "false");
  }
  if (!event.target.closest(".sent, #sentToolbar")) hideToolbar();
});
async function retranslate() {
  $("#moreMenu").hidden = true;
  $("#moreBtn").setAttribute("aria-expanded", "false");
  if (!data || !(await confirmRetranslate(cues.length, "这篇文章"))) return;
  const button = $("#retranslate");
  button.disabled = true;
  stopSpeech();
  closeWordCard();
  ++lessonRequest;
  lessonPendingKey = null;
  lessonCache.clear();
  try {
    const job = await api(`/api/reading/${encodeURIComponent(id)}/retranslate`, { method: "POST" });
    await waitForJob(job.id, { onUpdate: current => {
      button.textContent = current.stage === "queued" ? "排队中…" : `翻译中 ${Math.round(current.percent)}%`;
    } });
    const anchorIdx = pagedOn ? pages[currentPage]?.[0]?.cues?.[0]?.i : undefined;
    data = await api(`/api/reading/${encodeURIComponent(id)}`);
    cues = data.cues;
    translatedSentences.clear();
    hiddenBilingualSentences.clear();
    showMeta();
    render(anchorIdx);
    renderFocusList();
    if (lessonIndex >= cues.length) lessonIndex = -1;
    if (selectedIndex >= cues.length) selectedIndex = -1;
    if (lessonIndex >= 0) loadLesson();
    else $("#lessonFoot").hidden = true;
    toast("文章翻译已更新");
  } catch (error) {
    if (lessonIndex >= 0) loadLesson();
    toast(error.message);
  } finally { button.disabled = false; button.textContent = "↻ 重新翻译"; }
}
$("#retranslate").onclick = retranslate;
document.addEventListener("keydown", event => {
  if (document.querySelector("dialog[open]")) return;
  if (event.key === "Tab" && !widePanel.matches && !$("#companion").hidden) {
    const available = $$("button, select, input, textarea, a[href], [tabindex]", $("#companion"))
      .filter(element => !element.disabled && element.tabIndex >= 0 && element.getClientRects().length);
    if (available.length) {
      const position = available.indexOf(document.activeElement);
      if (position < 0 || (event.shiftKey && position === 0) || (!event.shiftKey && position === available.length - 1)) {
        event.preventDefault();
        available[event.shiftKey ? available.length - 1 : 0].focus();
      }
    }
    return;
  }
  if (event.key === "Escape") {
    closeWordCard();
    hideToolbar();
    hideHighlightToolbar(true);
    $("#moreMenu").hidden = true;
    $("#moreBtn").setAttribute("aria-expanded", "false");
    if (!widePanel.matches && !$("#companion").hidden) { setPanel(false); $("#panelBtn").focus(); }
    return;
  }
  if (event.metaKey || event.ctrlKey || event.altKey || event.target.closest("input, textarea, select, [contenteditable]") || event.target?.isContentEditable) return;
  if (event.key.toLowerCase() === "v") { event.preventDefault(); setConnectedSpeechMode(!connectedSpeechOn); return; }
  if (pagedOn && !event.defaultPrevented) {
    const inWordNav = Boolean(event.target.closest("#body .sent, .w[data-w], mark[data-key]"));
    if (event.key === "PageUp" && !event.target.closest(".w[data-w], mark[data-key]")) {
      if (currentPage > 0) { event.preventDefault(); setPage(currentPage - 1); }
      return;
    }
    if (event.key === "PageDown" && !event.target.closest(".w[data-w], mark[data-key]")) {
      if (currentPage < pages.length - 1) { event.preventDefault(); setPage(currentPage + 1); }
      return;
    }
    if (!inWordNav && !event.target.closest(".article-tabs")) {
      if (event.key === "ArrowLeft" && currentPage > 0) { event.preventDefault(); setPage(currentPage - 1); return; }
      if (event.key === "ArrowRight" && currentPage < pages.length - 1) { event.preventDefault(); setPage(currentPage + 1); return; }
    }
  }
  if (event.key.toLowerCase() === "c") setZh(!zhOn);
  if (event.key.toLowerCase() === "m") setMarksOn(!marksOn);
});
window.addEventListener("profilechange", () => {
  lessonCache.clear();
  if (!pageReady) return;
  render(pagedOn ? pages[currentPage]?.[0]?.cues?.[0]?.i : undefined);
  showMeta();
  renderFocusList();
  if (lessonIndex >= 0) loadLesson();
});
window.addEventListener("scroll", () => {
  updateProgress();
  scheduleConnectedSpeechLoad();
  positionToolbar();
  positionHighlightToolbar();
  if (progressReady) {
    const firstVisible = $$("#body .sent").find(sentence => sentence.getBoundingClientRect().bottom > 120);
    const index = Number(firstVisible?.dataset.i);
    if (firstVisible && index !== progressSentence) queueBookProgress(index);
  }
  const last = $("#body .para:last-child .sent:last-child");
  const bottom = last?.getBoundingClientRect().bottom;
  const onLastPage = !pagedOn || !pages.length || currentPage >= pages.length - 1;
  if (onLastPage && data?.section === "classic" && pageReady && scrollY > 80 && bottom > 0 && bottom <= innerHeight) {
    saveChapterProgress(true);
  }
}, { passive: true });
$("#body")?.addEventListener("scroll", () => {
  scheduleConnectedSpeechLoad();
  positionToolbar();
  positionHighlightToolbar();
}, { passive: true });
window.addEventListener("resize", () => {
  updateProgress();
  positionToolbar();
  positionHighlightToolbar();
  if (pageReady && pagedOn) {
    clearTimeout(resizeRepaginateTimer);
    resizeRepaginateTimer = setTimeout(repaginate, 150);
  }
});
window.addEventListener("sidebarchange", () => repaginate());
$("#body").addEventListener("load", event => {
  const img = event.target;
  if (img?.tagName !== "IMG") return;
  const key = img.currentSrc || img.src;
  if (key && !loadedImages.has(key)) {
    loadedImages.add(key);
    repaginate();
  }
}, true);
window.addEventListener("hashchange", () => {
  const match = location.hash.match(/^#s(\d+)$/);
  if (match) goToSentence(Number(match[1]));
});
let lastActive = Date.now(), readPending = 0;
for (const type of ["scroll", "click", "keydown", "pointermove"]) {
  addEventListener(type, () => { lastActive = Date.now(); }, { passive: true });
}
setInterval(() => {
  if (document.visibilityState === "visible" && Date.now() - lastActive < 120000) readPending += 15;
  if (readPending >= 60) { logStudyTime("read", readPending); readPending = 0; }
}, 15000);
window.addEventListener("pagehide", () => {
  beaconBookProgress();
  stopSpeech();
  closeWordCard();
  if (readPending) logStudyTime("read", readPending, true);
});
window.addEventListener("storage", event => {
  if (event.key === null || event.key === "readingEyeCare") setEyeCare(storedFlag("readingEyeCare"), false);
  if (event.key === null || event.key === "readingPaged") setPagedMode(readPagedFlag(), false);
  if (event.key === null || event.key === "readingMarks") setMarksOn(readMarksFlag(), false);
});
widePanel.addEventListener("change", event => setPanel(event.matches));
setEyeCare(storedFlag("readingEyeCare"), false);
updateMarksUI();
updatePageModeUI();
setSize(readPreference("textSize"), false);
setPanel(widePanel.matches);
function renderCover() {
  const cover = $("#articleCover"), img = $("#articleCoverImg");
  const show = Boolean(data?.coverImageLocal) && (!pagedOn || currentPage === 0);
  if (!show) { cover.hidden = true; return; }
  img.alt = data.title || "";
  img.onerror = () => { cover.hidden = true; };
  img.onload = () => {
    const key = img.currentSrc || img.src;
    if (key && !loadedImages.has(key)) {
      loadedImages.add(key);
      repaginate();
    }
  };
  if (img.getAttribute("src") !== data.coverImageLocal) img.src = data.coverImageLocal;
  cover.hidden = false;
}

async function loadSummary() {
  if (summaryLoading) return;
  summaryLoading = true;
  const content = $("#summaryContent");
  try {
    summaryData = await api(`/api/reading/${encodeURIComponent(id)}/summary`);
    const words = summaryData.saved_words || [];
    const recommended = summaryData.recommended_words || [];
    content.innerHTML = `<p class="article-summary-counts">已收藏 <strong>${Number(summaryData.saved_word_count) || 0}</strong> 个生词 · <strong>${Number(summaryData.saved_sentence_count) || 0}</strong> 个句子</p>
      ${words.length ? `<p class="article-summary-words">${words.map(word => `<span>${esc(word.en)}</span>`).join("")}</p>` : '<p class="muted">本篇还没有收藏生词。</p>'}
      ${recommended.length ? `<h3>推荐收藏</h3><div class="article-summary-recommendations">${recommended.map((word, index) =>
        `<div><div><b>${esc(word.en)}</b>${word.zh ? `<div class="article-summary-zh">${formatMeaningHtml(word.zh)}</div>` : ""}</div><button type="button" class="btn" data-summary-save="${index}" data-save="${esc(saveKey(word))}">收藏</button></div>`
      ).join("")}</div>` : ""}`;
  } catch (error) {
    content.innerHTML = `<p class="err">小结加载失败：${esc(error.message)}</p><button type="button" class="btn" id="retrySummary">重试</button>`;
    $("#retrySummary").onclick = loadSummary;
  } finally {
    summaryLoading = false;
  }
}
$("#summaryContent").addEventListener("click", async event => {
  const button = event.target.closest("[data-summary-save]");
  if (!button || button.disabled) return;
  event.stopPropagation();
  const word = summaryData?.recommended_words?.[Number(button.dataset.summarySave)];
  const cue = cues.find(item => item.i === word?.sentenceIndex);
  if (!word || !cue) { toast("该词缺少原句，无法收藏"); return; }
  button.disabled = true;
  try {
    await toggleSaved(button, cue, { articleId: id, sentenceIndex: cue.i }, word);
    await loadSummary();
  } catch (error) { toast(error.message); button.disabled = false; }
});
const articleCompletedKey = `readingCompleted:${id}`;
function showArticleCompleted(storage) {
  $("#summaryComplete").textContent = "已标记为已读";
  $("#summaryComplete").disabled = true;
  $("#summaryStatus").textContent = storage === "local" ? "本篇已标记为已读（仅此浏览器）。" : "本篇已标记为已读。";
}
async function saveArticleCompleted() {
  let storage = "server";
  try {
    await api(`/api/reading/${encodeURIComponent(id)}/progress`, { method: "POST", body: { completed: true } });
  } catch (error) {
    if (error.status !== 404) { toast(`标记已读失败：${error.message}`); return false; }
    storage = "local";
  }
  try { localStorage.setItem(articleCompletedKey, storage); }
  catch {
    if (storage === "local") { toast("无法保存已读状态，请检查浏览器存储设置。"); return false; }
  }
  showArticleCompleted(storage);
  return true;
}
$("#summaryComplete").onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  const saved = data.section === "classic" ? await saveChapterProgress(true) : await saveArticleCompleted();
  if (saved && data.section === "classic") {
    const { next } = chapterNavNeighbors();
    if (next) { await openNeighbor({ dataset: { chapter: next.chapterIndex }, disabled: false }); }
    else $("#summaryStatus").textContent = "本章已读。";
  }
  if (!saved || data.section === "classic") button.disabled = false;
};
$("#summaryVocab").href = `/vocab?article=${encodeURIComponent(id)}`;
const summaryObserver = new IntersectionObserver(entries => {
  if (entries.some(entry => entry.isIntersecting) && !summaryData) loadSummary();
}, { rootMargin: "200px" });
summaryObserver.observe($("#articleSummary"));
function openLightbox(src, alt) {
  if (!src) return;
  $("#lightboxImg").src = src;
  $("#lightboxImg").alt = alt || "";
  $("#imageLightbox").showModal();
}
$("#articleCoverImg").addEventListener("click", () => openLightbox($("#articleCoverImg").src, $("#articleCoverImg").alt));
$("#body").addEventListener("click", event => {
  const img = event.target.closest(".article-inline-figure img");
  if (img) openLightbox(img.src, img.alt);
});
$("#lightboxClose").addEventListener("click", () => $("#imageLightbox").close());
$("#imageLightbox").addEventListener("click", event => {
  if (event.target === $("#imageLightbox")) $("#imageLightbox").close();
});
async function loadArticlePage(unit = null) {
  if (!id || id === "reading") { $("#title").textContent = "文章不存在"; $("#body").innerHTML = '<p class="empty">缺少文章 ID。</p>'; return; }
  unsubscribeEnrichment?.();
  enrichmentRequest += 1;
  try {
    data = unit || await api(`/api/reading/${encodeURIComponent(id)}`);
    if (data?.content_status === "failed" && !data.paragraphs?.length && !data.cues?.length) {
      data = normalizeReadingUnit(data);
      $("#title").textContent = data.title || "文章加载失败";
      showReadingFailure(data.error_reason);
      return;
    }
    if (data && (data.contentCached === false || data.content_status === "meta_only") && !data.paragraphs?.length) {
      document.title = `${data.title} · EchoLoop`;
      $("#title").textContent = data.title;
      const metaParts = [data.sourceName, data.category, data.publishedAt].filter(Boolean);
      $("#meta").textContent = metaParts.join(" · ");
      $("#articleCover").hidden = true;
      $("#body").innerHTML = `
        <div class="article-fetching" role="status">
          <p class="article-fetching-msg">正在获取外刊原文与配图…</p>
          <div class="lesson-skeleton"><i></i><i></i><i></i></div>
        </div>`;
      data = await api(`/api/periodicals/${encodeURIComponent(id)}/fetch`, { method: "POST", body: {} });
    }
    data = normalizeReadingUnit(data);
    if (data.content_status === "failed" && !data.cues.length) { showReadingFailure(data.error_reason); return; }
    cues = data.cues;
    if (data.section !== "classic") {
      api(`/api/reading/${encodeURIComponent(id)}/progress`, { method: "POST", body: { completed: false } }).catch(() => {});
      if (data.completedAt) showArticleCompleted("server");
      try {
        const completed = localStorage.getItem(articleCompletedKey);
        if (!data.completedAt && (completed === "local" || completed === "server")) showArticleCompleted(completed);
      } catch {}
    }
    const displayTitle = data.displayTitle || data.title;
    document.title = `${displayTitle} · EchoLoop`;
    $("#title").textContent = displayTitle;
    pageReady = true;
    showMeta();
    render();
    renderFocusList();
    if (data.content_status === "raw_ready" || data.images_pending) pollEnrichment();
    await Promise.all([loadLanguage(), loadSavedWords(), sentencesReady, loadHighlights()]);
    render(pagedOn ? pages[currentPage]?.[0]?.cues?.[0]?.i : undefined);
    renderFocusList();
    setupChapterNavigation().catch(error => toast(error.message));
    const match = location.hash.match(/^#s(\d+)$/);
    if (match) goToSentence(Number(match[1]));
  } catch (error) {
    $("#title").textContent = data?.title || "文章加载失败";
    if (data?.contentCached === false) {
      showReadingFailure(error.message);
      return;
    }
    $("#body").innerHTML = `
      <div class="article-fetching">
        <p class="err">${esc(error.message)}</p>
        <button type="button" class="btn primary" id="retryFetchBtn">重试抓取</button>
      </div>`;
    $("#retryFetchBtn")?.addEventListener("click", () => loadArticlePage());
  }
}
function normalizeReadingUnit(unit) {
  const normalized = { ...unit };
  normalized.sourceName ||= unit.source_name;
  normalized.publishedAt ||= unit.published_at;
  normalized.section ||= unit.source_type === "classic_chapter" ? "classic" : unit.source_type;
  normalized.bookId ||= unit.book_id;
  normalized.chapterIndex ??= unit.chapter_index;
  normalized.inlineImages ||= (unit.images || []).map(image => ({
    localUrl: image.local_path || image.url, afterParagraphIndex: image.after_paragraph,
    alt: image.alt || "", caption: image.caption || ""
  }));
  let items = unit.cues?.length ? unit.cues : unit.sentences?.length ? unit.sentences : null;
  if (!items) {
    items = (unit.paragraphs || []).flatMap((paragraph, paragraphIndex) =>
      (String(paragraph).match(/[^.!?]+(?:[.!?]+["'”’)]*|$)/g) || []).map(text => ({ text: text.trim(), p: paragraphIndex }))
    );
  }
  normalized.cues = items.map((item, index) => {
    const cue = typeof item === "string" ? { text: item } : item;
    return { ...cue, i: cue.i ?? index, p: cue.p ?? cue.paragraph_index ?? 0, marks: cue.marks || [], notes: cue.notes || {} };
  }).filter(cue => cue.text);
  return normalized;
}
function showReadingFailure(reason) {
  $("#enrichmentStatus").hidden = true;
  $("#body").innerHTML = `<div class="article-fetching"><p class="err">原文获取失败${reason ? `：${esc(reason)}` : ""}。</p>
    <button type="button" class="btn" id="retryFetchBtn">重试抓取</button>
    <form id="manualRecovery"><label for="manualText">${data.section === "periodical" ? "也可以粘贴本篇原文" : "也可以粘贴原文，创建手动文章"}</label><textarea id="manualText" rows="7" required></textarea>
    <button type="submit" class="btn primary">开始精读</button><div id="manualJob" hidden></div></form></div>`;
  $("#retryFetchBtn").onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = "正在重试…";
    try {
      const unit = data.section === "periodical" ? await api(`/api/periodicals/${encodeURIComponent(id)}/retry`, { method: "POST", body: {} }) : null;
      await loadArticlePage(unit);
    } catch (error) { toast(error.message); button.disabled = false; button.textContent = "重试抓取"; }
  };
  $("#manualRecovery").onsubmit = async event => {
    event.preventDefault();
    const button = event.currentTarget.querySelector("button");
    button.disabled = true;
    try {
      if (data.section === "periodical") {
        const unit = await api(`/api/periodicals/${encodeURIComponent(id)}/manual_content`, { method: "POST", body: { content: $("#manualText").value.trim() } });
        await loadArticlePage(unit);
        return;
      }
      const initial = await api("/api/reading", { method: "POST", body: { title: data.title, text: $("#manualText").value.trim() } });
      $("#manualJob").hidden = false;
      const job = await waitForJob(initial.id, { onUpdate: current => {
        $("#manualJob").textContent = `${current.stageLabel || "正在处理"} ${Math.round(Number(current.percent) || 0)}%`;
      } });
      location.href = `/reading/${encodeURIComponent(job.videoId)}`;
    } catch (error) { toast(error.message); button.disabled = false; }
  };
}
function pollEnrichment() {
  unsubscribeEnrichment?.();
  const status = $("#enrichmentStatus");
  status.hidden = false;
  status.textContent = data.content_status === "enriched" ? "正在加载配图…" : "原文已就绪，正在准备译文与重点词…";
  unsubscribeEnrichment = subscribeReadingEnrichment(id, { onUpdate: async snapshot => {
    const request = ++enrichmentRequest;
    try {
      const unit = Array.isArray(snapshot.sentences) || Array.isArray(snapshot.cues)
        ? snapshot : await api(`/api/reading/${encodeURIComponent(id)}`);
      const updated = normalizeReadingUnit(unit);
      if (request !== enrichmentRequest) return;
      if (updated.content_status === "failed") {
        data = { ...data, ...updated };
        cues = data.cues;
        render();
        renderCover();
        status.textContent = "译文准备失败，仍可阅读已获取的原文。";
        return;
      }
      if (updated.content_status === "enriched") {
        const visible = $$("#body .sent").find(sentence => sentence.getBoundingClientRect().bottom > 100);
        const text = cues[Number(visible?.dataset.i)]?.text || "";
        const top = visible?.getBoundingClientRect().top;
        data = { ...data, ...updated };
        cues = data.cues;
        const matchedIndex = cues.findIndex(cue => cue.text === text || (text.length > 15 && cue.text.includes(text.slice(0, 30))));
        render(matchedIndex >= 0 ? matchedIndex : undefined);
        renderFocusList();
        showMeta();
        const anchor = document.getElementById(`s${Math.max(matchedIndex, 0)}`);
        if (visible && anchor && Number.isFinite(top)) window.scrollBy(0, anchor.getBoundingClientRect().top - top);
        status.textContent = updated.images_pending ? "正在加载配图…" : "译文与重点词已更新。";
        return;
      }
      if (updated.content_status !== "raw_ready") status.textContent = "译文状态暂不可用，仍可阅读原文。";
    } catch {
      if (request === enrichmentRequest) status.textContent = "译文更新暂不可用，仍可阅读原文。";
    }
  }, onError: error => {
    status.textContent = error.timeout ? "后台处理超时，可刷新页面重试" : "译文更新暂不可用，仍可阅读原文。";
  } });
}
window.addEventListener("pageshow", event => {
  if (event.persisted && (data?.content_status === "raw_ready" || data?.images_pending)) pollEnrichment();
});
loadArticlePage();
