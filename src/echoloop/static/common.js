// Shared helpers for EchoLoop pages.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const preferenceOptions = {
  appearance: [["system", "跟随系统"], ["light", "浅色"], ["dark", "深色"]],
  colorScheme: [["ink", "素墨金"], ["slate", "靛青蓝"], ["emerald", "松石绿"], ["amber", "暖琥珀"], ["plum", "暮紫灰"]],
  readingFont: [["serif", "经典衬线"], ["sans", "现代无衬线"], ["book", "书卷衬线"], ["mono", "等宽清晰"]],
  eyeCarePalette: [["parchment", "暖米纸"], ["sage", "豆沙绿"], ["sepia", "复古羊皮"], ["gray", "柔灰纸"]],
  nowColor: [["green", "淡绿"], ["yellow", "淡黄"], ["blue", "淡蓝"]],
  quality: [["480", "480p"], ["720", "720p"], ["1080", "1080p"], ["1440", "1440p"], ["2160", "2160p"], ["best", "最高可用"]],
  speed: ["0.6", "0.75", "0.9", "1", "1.25", "1.5"].map(rate => [rate, rate + "×"]),
  vocabLevel: [["5.5", "5.5 及以下"], ["6", "6 分"], ["6.5", "6.5 分"], ["7", "7 分"], ["7.5", "7.5 及以上"], ["general", "不限考纲"]],
  voice: [["us", "美式 · 四六级"], ["uk", "英式 · 雅思"], ["uk-male", "英式男声 · 雅思"], ["au", "澳式"]],
  ttsEngine: [["neural", "神经语音"], ["system", "系统语音"]],
  csAccent: [["en-US", "美式发音 (en-US)"], ["en-GB", "英式发音 (en-GB)"]],
  csStyle: [["careful", "慢速精读 (careful)"], ["natural", "自然中速 (natural)"], ["casual", "快速口语 (casual)"]],
  csDisplay: [["learner", "教学易读音标 (learner)"], ["ipa", "严格国际音标 (IPA)"]],
};
const preferenceDefaults = {
  appearance: "system",
  colorScheme: "ink",
  readingFont: "serif",
  eyeCarePalette: "parchment",
  textSize: "1",
  quality: "720",
  speed: "1",
  vocabLevel: "6",
  zh: true,
  marks: true,
  follow: true,
  autoPause: false,
  loop: false,
  karaoke: true,
  gloss: true,
  nowColor: "green",
  voice: "us",
  ttsEngine: "neural",
  pageTurnAnim: true,
  csAccent: "en-US",
  csStyle: "natural",
  csDisplay: "learner",
};

// Continuous preferences: [min, max]. Stored as a string number.
const preferenceRanges = { textSize: [0.8, 1.8] };

function readPreference(name) {
  const fallback = preferenceDefaults[name];
  let value;
  try { value = localStorage.getItem(name); } catch {}
  if (typeof fallback === "boolean") {
    if (value === "1") return true;
    if (value === "0") return false;
    return fallback;
  }
  if (preferenceRanges[name]) {
    const [min, max] = preferenceRanges[name];
    const n = parseFloat(value);
    return Number.isFinite(n) ? String(Math.min(max, Math.max(min, Math.round(n * 100) / 100))) : fallback;
  }
  return preferenceOptions[name].some(([option]) => option === value) ? value : fallback;
}

const systemAppearance = window.matchMedia("(prefers-color-scheme: dark)");

function applyAppearance() {
  const appearance = readPreference("appearance");
  const systemTheme = systemAppearance.matches ? "dark" : "light";
  document.documentElement.dataset.theme = appearance === "system" ? systemTheme : appearance;
  // Subtitle / study-text size; app.css multiplies reading text by --text-scale.
  document.documentElement.style.setProperty("--text-scale", readPreference("textSize"));
  document.documentElement.dataset.now = readPreference("nowColor");
  document.documentElement.dataset.palette = readPreference("colorScheme");
  document.documentElement.dataset.font = readPreference("readingFont");
  document.documentElement.dataset.eyecarePalette = readPreference("eyeCarePalette");
}

applyAppearance();
systemAppearance.addEventListener("change", applyAppearance);
window.addEventListener("pageshow", () => {
  applyAppearance();
  applySidebarCollapsed(storedFlag("sidebarCollapsed"));
});
window.addEventListener("storage", event => {
  if (event.key === null || ["appearance", "textSize", "nowColor", "colorScheme", "readingFont", "eyeCarePalette"].includes(event.key)) applyAppearance();
  if (event.key === null || event.key === "sidebarCollapsed") applySidebarCollapsed(storedFlag("sidebarCollapsed"));
});

const workspaceNav = $(".workspace-nav");
// Sidebar: the brand opens the home page; study tools are grouped by skill.
const NAV_GROUPS = [
  ["input", "精听精读", [
    ["/listening", "视频精听", "import"],
    ["/reading", "文章精读", "reading"],
    ["/knowledge", "语音知识", "knowledge"],
  ]],
  ["words", "词句积累", [
    ["/review", "今日复习", "review"],
    ["/vocab", "单词短语", "bookmark"],
    ["/sentences", "金句摘录", "sentences"],
    ["/wordbook", "词书", "wordbook"],
  ]],
  ["output", "口语写作", [
    ["/speaking", "口语练习", "speaking"],
    ["/writing", "写作与翻译", "writing"],
  ]],
];
// 单词区共有四个标签页；各单词/句库页面顶部统一展示在 #wordTabs 中。
const WORD_TABS = [["/review", "今日复习"], ["/wordbook", "词书"], ["/vocab", "单词短语"], ["/sentences", "金句摘录"]];
function renderWordTabs() {
  const nav = $("#wordTabs");
  if (!nav) return;
  nav.innerHTML = WORD_TABS.map(([href, label]) =>
    `<a class="btn${location.pathname === href ? " on" : ""}" href="${href}"${location.pathname === href ? ' aria-current="page"' : ""}>${label}</a>`).join("");
}
renderWordTabs();
function storedFlag(key) { try { return localStorage.getItem(key) === "1"; } catch { return false; } }
function storeFlag(key, on) { try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* private mode */ } }

function applySidebarCollapsed(collapsed) {
  const on = Boolean(collapsed);
  const changed = document.documentElement.dataset.sidebarCollapsed !== (on ? "1" : "0");
  document.documentElement.dataset.sidebarCollapsed = on ? "1" : "0";
  const workspace = $(".workspace");
  if (workspace) workspace.classList.toggle("sidebar-collapsed", on);
  const toggle = $("#sidebarToggle");
  if (toggle) toggle.setAttribute("aria-expanded", String(!on));
  const expand = $("#sidebarExpand");
  if (expand) {
    expand.hidden = !on;
    expand.setAttribute("aria-expanded", String(!on));
  }
  if (changed) window.dispatchEvent(new CustomEvent("sidebarchange", { detail: { collapsed: on } }));
}

function setSidebarCollapsed(collapsed, moveFocus = false) {
  const on = Boolean(collapsed);
  storeFlag("sidebarCollapsed", on);
  applySidebarCollapsed(on);
  if (moveFocus) {
    (on ? $("#sidebarExpand") : $("#sidebarToggle"))?.focus({ preventScroll: true });
  }
}

if (workspaceNav) {
  if (!workspaceNav.id) workspaceNav.id = "sideNav";
  let current = location.pathname;
  if (current === "/home.html") current = "/";
  if (current.startsWith("/player/") || current === "/index.html") current = "/listening";
  if (current.startsWith("/reading/")) current = "/reading";
  if (current === "/level") current = "/goals";
  const link = (href, label, icon) => `
    <a class="workspace-link" href="${href}"${href === current ? ' aria-current="page"' : ""}>
      <span class="nav-icon nav-${icon}" aria-hidden="true"></span><span>${label}</span>
      ${icon === "mistakes" ? '<span class="nav-badge" id="mistakeBadge" hidden></span>' : ""}
      ${icon === "review" ? '<span class="nav-badge" id="reviewBadge" hidden></span>' : ""}
    </a>`;
  const collapsed = storedFlag("recentCollapsed");
  const sidebarCollapsed = storedFlag("sidebarCollapsed");
  workspaceNav.innerHTML = `
    <div class="workspace-brand">
      <a class="workspace-label" href="/"${current === "/" ? ' aria-current="page"' : ""} title="首页">
        <span class="workspace-mark" aria-hidden="true"></span><span>EchoLoop</span></a>
      <button type="button" class="sidebar-toggle" id="sidebarToggle" aria-label="收起侧边栏" aria-controls="${esc(workspaceNav.id)}" aria-keyshortcuts="Control+\\ Meta+\\" aria-expanded="${!sidebarCollapsed}" title="收起侧边栏 (⌘\\)">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/><path d="m16 9-3 3 3 3"/></svg>
      </button>
    </div>
    <button type="button" class="workspace-search" aria-label="全局搜索" aria-keyshortcuts="Control+K Meta+K">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></svg>
      <span class="workspace-search-label">全局搜索</span><kbd aria-hidden="true">Ctrl K</kbd>
    </button>
    <a class="goal-card" href="/goals"${current === "/goals" ? ' aria-current="page"' : ""}>
      <span class="goal-card-head"><span class="goal-card-icon" aria-hidden="true"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/></svg></span><b>我的目标</b></span>
      <span class="goal-card-line" id="goalLine">定一个目标分数</span>
      <span class="goal-card-bar" aria-hidden="true"><i id="goalBar"></i></span>
      <span class="goal-card-meta" id="goalMeta"></span>
    </a>
    <nav class="workspace-groups" aria-label="主要导航">${NAV_GROUPS.map(([id, title, links]) => `
      <section class="nav-group nav-group-${id}" aria-labelledby="navGroup-${id}">
        <div class="nav-group-title" id="navGroup-${id}">${title}</div>
        <div class="workspace-links">${links.map(([href, label, icon]) => link(href, label, icon)).join("")}</div>
      </section>`).join("")}
    </nav>
    <section class="workspace-recent${collapsed ? " collapsed" : ""}" hidden>
      <button type="button" class="workspace-subhead recent-toggle" aria-expanded="${!collapsed}" aria-controls="recentList">
        <span>最近在看</span><span class="recent-chevron" aria-hidden="true"></span>
      </button>
      <div class="recent-list" id="recentList"${collapsed ? " hidden" : ""}></div>
    </section>
    <div class="workspace-footer">${link("/settings", "设置", "settings")}</div>`;
  const workspace = workspaceNav.closest(".workspace");
  let expandBtn = $("#sidebarExpand");
  if (workspace && !expandBtn) {
    expandBtn = document.createElement("button");
    expandBtn.type = "button";
    expandBtn.id = "sidebarExpand";
    expandBtn.className = "sidebar-expand";
    expandBtn.setAttribute("aria-label", "展开侧边栏");
    expandBtn.setAttribute("aria-controls", workspaceNav.id);
    expandBtn.setAttribute("aria-keyshortcuts", "Control+\\ Meta+\\");
    expandBtn.title = "展开侧边栏 (⌘\\)";
    expandBtn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/><path d="m14 9 3 3-3 3"/></svg>';
    workspace.appendChild(expandBtn);
  }
  applySidebarCollapsed(sidebarCollapsed);
  $("#sidebarToggle").addEventListener("click", () => setSidebarCollapsed(true, true));
  expandBtn?.addEventListener("click", () => setSidebarCollapsed(false, true));
  const searchModule = import("/static/js/shared/search.js");
  const searchButton = $(".workspace-search");
  if (/Mac|iPhone|iPad/.test(navigator.platform)) $("kbd", searchButton).textContent = "⌘ K";
  searchButton.addEventListener("click", () => searchModule.then(({ openSearch }) => openSearch()));
  document.addEventListener("keydown", event => {
    if (event.isComposing || event.keyCode === 229) return;
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (!event.repeat) searchModule.then(({ toggleSearch }) => toggleSearch());
      return;
    }
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && (event.key === "\\" || event.code === "Backslash")) {
      if (event.target.closest?.("input, textarea, select, [contenteditable]") || event.target?.isContentEditable) return;
      event.preventDefault();
      if (!event.repeat) setSidebarCollapsed(!storedFlag("sidebarCollapsed"));
    }
  });
  $(".recent-toggle").addEventListener("click", event => {
    const open = event.currentTarget.getAttribute("aria-expanded") !== "true";
    event.currentTarget.setAttribute("aria-expanded", open);
    $("#recentList").hidden = !open;
    $(".workspace-recent").classList.toggle("collapsed", !open);
    storeFlag("recentCollapsed", !open);
  });
  refreshSidebar();
}

// Mistake count and "recently watched" come from the server; refreshed after dictation and on return to a page.
async function refreshSidebar() {
  if (!workspaceNav) return;
  let info;
  try { info = await api("/api/sidebar"); } catch { return; }
  const badge = $("#mistakeBadge");
  if (badge) {
    badge.hidden = !info.mistakes;
    badge.textContent = info.mistakes > 99 ? "99+" : info.mistakes;
    badge.title = `${info.mistakes} 句待重练`;
  }
  const reviewBadge = $("#reviewBadge");
  if (reviewBadge) {
    reviewBadge.hidden = !info.review;
    reviewBadge.textContent = info.review > 99 ? "99+" : info.review;
    reviewBadge.title = `${info.review} 个词待复习`;
  }
  const g = info.goal;
  if (g) {
    $("#goalLine").textContent = g.current === null && g.target === null ? "定一个目标分数"
      : `${g.current ?? "?"} → ${g.target ?? "?"} 分 · ${g.stageLabel}`;
    $("#goalBar").style.width = `${Math.round(g.done / Math.max(1, g.total) * 100)}%`;
    $("#goalMeta").textContent = g.done >= g.total ? "今天的计划都完成了" : `今天完成 ${g.done} / ${g.total} 项`;
  }
  const playing = location.pathname.startsWith("/player/") ? decodeURIComponent(location.pathname.split("/").pop()) : null;
  $(".workspace-recent").hidden = !info.recent.length;
  $("#recentList").innerHTML = info.recent.map(v => {
    const pct = v.duration ? Math.min(100, Math.round(v.time / v.duration * 100)) : 0;
    return `
      <a class="recent-item" href="/player/${encodeURIComponent(v.id)}?t=${v.time}"${v.id === playing ? ' aria-current="page"' : ""} title="${esc(v.title)}">
        <span class="recent-title">${esc(v.title)}</span>
        <span class="recent-meta">${fmtTime(v.time)} / ${fmtTime(v.duration)}${v.dictated ? ` · 听写 ${v.dictated}/${v.cueCount}` : ""}</span>
        <span class="recent-bar" aria-hidden="true"><i style="width:${pct}%"></i></span>
      </a>`;
  }).join("");
}
window.addEventListener("pageshow", event => { if (event.persisted) refreshSidebar(); });

// Pages are read from disk on every request, but the server's Python code only changes after a restart.
// When the code on disk is newer than the running server, offer the restart here.
async function checkVersion() {
  let info;
  try { info = await api("/api/version"); } catch { return; }
  if (!info.stale || info.local === false || $("#updateBar")) return;
  const bar = document.createElement("div");
  bar.id = "updateBar";
  bar.className = "update-bar";
  bar.setAttribute("role", "status");
  bar.innerHTML = `<span>程序已更新，重启后台服务后生效。</span><button type="button" class="btn primary">立即重启</button>`;
  const button = $("button", bar);
  button.onclick = async () => {
    button.disabled = true;
    button.textContent = "正在重启…";
    try { await api("/api/restart", { method: "POST" }); } catch { /* the server may already be going down */ }
    for (let i = 0; i < 60; i++) {
      await new Promise(resolve => setTimeout(resolve, 500));
      try { if (!(await api("/api/version")).stale) { location.reload(); return; } } catch { /* still starting */ }
    }
    button.textContent = "重启没有完成，请重新打开 EchoLoop";
  };
  document.body.prepend(bar);
}
checkVersion();

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const POS_GROUP_MAP = {
  n: "n", pl: "n",
  v: "v", vt: "v", vi: "v", aux: "v", modal: "v", "link-v": "v",
  a: "adj", adj: "adj",
  ad: "adv", adv: "adv",
  prep: "prep",
  conj: "conj",
  pron: "pron", art: "pron", det: "pron",
  num: "other", int: "other", abbr: "other",
};
const POS_TOKEN_PATTERN = "(?:link-v|modal|pron|prep|conj|abbr|adv|adj|aux|art|num|int|det|vt|vi|pl|ad|n|v|a)\\.";
const POS_SPLIT_RE = new RegExp(`(?:\\s+|[;；]\\s*)(?=${POS_TOKEN_PATTERN}(?:\\s|$))`, "gi");
const POS_LINE_RE = new RegExp(`^(${POS_TOKEN_PATTERN})\\s*(.*)$`, "i");

function posGroup(pos) {
  const key = String(pos || "").trim().toLowerCase().replace(/\.+$/, "");
  return POS_GROUP_MAP[key] || "other";
}

function posTagHtml(pos) {
  const raw = String(pos || "").trim();
  if (!raw) return "";
  return `<span class="pos-tag" data-pos="${posGroup(raw)}">${esc(raw)}</span>`;
}

function cleanMeaningBody(str) {
  const trimmed = String(str || "").trim().replace(/[;；\s]+$/g, "");
  if (!trimmed) return "";
  if (/[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(trimmed)) {
    return trimmed.replace(/\s*[;；]+\s*/g, "；").replace(/^；+|；+$/g, "");
  }
  return trimmed.replace(/\s*;\s*/g, "; ");
}

function formatMeaningHtml(text) {
  const raw = String(text ?? "").trim();
  if (!raw) return "";
  const lines = raw.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
  const segments = [];
  for (const line of lines) {
    for (const part of line.split(POS_SPLIT_RE)) {
      const trimmed = part.trim();
      if (trimmed) segments.push(trimmed);
    }
  }
  let hasPos = false;
  const rows = segments.map(seg => {
    const m = POS_LINE_RE.exec(seg);
    if (!m) return { pos: "", body: cleanMeaningBody(seg) || seg };
    hasPos = true;
    return { pos: m[1], body: cleanMeaningBody(m[2]) };
  });
  if (!hasPos) {
    const plain = rows.map(r => esc(r.body)).join("<br>");
    return `<div class="meaning-plain">${plain}</div>`;
  }
  return `<div class="meaning-list">${rows.map(r => {
    if (!r.pos) return `<div class="meaning-plain">${esc(r.body)}</div>`;
    return `<div class="meaning-row">${posTagHtml(r.pos)}${r.body ? `<span class="meaning-text">${esc(r.body)}</span>` : ""}</div>`;
  }).join("")}</div>`;
}

function fmtTime(t) {
  t = Math.max(0, Math.floor(t || 0));
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  const mm = String(m).padStart(h ? 2 : 1, "0"), ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: opts.body ? { "content-type": "application/json" } : undefined,
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error || `请求失败 ${r.status}`), { status: r.status });
  return data;
}

// Wrap words so each one can be clicked; key-point ranges become <mark>.
// Every word also gets data-k (its index in the cue) so the player can highlight the word being spoken.
const WORD_RE = /[A-Za-z][A-Za-z'’-]*/g;
function renderMarked(text, marks = []) {
  let k = 0;
  const words = (s, inMark) => {
    let html = "", end = 0;
    for (const match of s.matchAll(WORD_RE)) {
      const word = esc(match[0]);
      const rawLookup = match[0].replaceAll("’", "'");
      const isLearning = learningVocab.has(rawLookup.toLowerCase());
      const lookupWord = esc(rawLookup);
      html += esc(s.slice(end, match.index)) + (inMark
        ? `<span${isLearning ? ' class="is-learning"' : ""} data-k="${k++}">${word}</span>`
        : `<span class="w${isLearning ? " is-learning" : ""}" data-w="${lookupWord}" data-k="${k++}">${word}</span>`);
      end = match.index + match[0].length;
    }
    return html + esc(s.slice(end));
  };
  let out = "", pos = 0;
  for (const m of [...marks].sort((a, b) => a.s - b.s)) {
    if (m.s < pos) continue;
    out += words(text.slice(pos, m.s), false);
    out += `<mark class="${m.type}" data-key="${esc(m.key)}">${words(text.slice(m.s, m.e), true)}</mark>`;
    pos = m.e;
  }
  return out + words(text.slice(pos), false);
}

// Word / phrase layout: the caption is cut into columns, English on top and its Chinese underneath.
// `seg` (from API translation) groups words into phrases with a Chinese meaning in context;
// words outside any phrase show their dictionary gloss from `gloss`. Words keep data-k (same numbering
// as renderMarked), so lookups and the spoken-word highlight keep working.
// Which Chinese goes under the English. One rule everywhere:
//  * API translation comes aligned phrase by phrase (seg): each phrase shows the model's Chinese, the other
//    words their dictionary meaning;
//  * offline translation has no alignment, and word-by-word dictionary meanings would contradict the sentence
//    translation: only the whole sentence is shown (click a word to look it up);
//  * English-only learners have no sentence translation, so English definitions stay under the words.
function interlinearFor(c, translator) {
  if (Array.isArray(c.seg) && c.seg.length) return true;
  return translator === "none" && Array.isArray(c.gl);
}
// hover text naming where each line under the English comes from
const SOURCE_PHRASE = "短语对照：模型翻译";
const SOURCE_DICT = "单词释义：词典直译";
// a line the offline model was unsure about (translate.py LOW_SCORE): a small "?" and this hover text
const ZH_LOW = "离线翻译可能不准，以英文为准";
function zhLowAttrs(c) { return c.zhLow ? ` data-low title="${esc(ZH_LOW)}"` : ""; }

function renderInterlinear(text, marks = [], gloss = [], seg = []) {
  gloss = gloss || []; seg = seg || [];
  const matches = [...text.matchAll(WORD_RE)];
  const sortedMarks = [...marks].sort((a, b) => a.s - b.s);
  const markAt = (s, e) => sortedMarks.find(m => m.s <= s && e <= m.e);
  const segAt = (s, e) => seg.findIndex(g => g.s <= s && e <= g.e);
  const groups = [];
  let group = null;
  const lead = text.slice(0, matches[0]?.index ?? text.length).trim();
  if (lead) groups.push({ html: esc(lead), zh: "", id: "lead" });
  matches.forEach((m, k) => {
    const s = m.index, e = s + m[0].length;
    const next = matches[k + 1]?.index ?? text.length;
    const [, attach, rest] = text.slice(e, next).match(/^(\S*)\s*([\s\S]*?)\s*$/);
    const si = segAt(s, e);
    const mark = markAt(s, e);
    const rawLookup = m[0].replaceAll("’", "'");
    const isLearning = learningVocab.has(rawLookup.toLowerCase());
    let word = mark
      ? `<mark class="${mark.type}" data-key="${esc(mark.key)}"><span${isLearning ? ' class="is-learning"' : ""} data-k="${k}">${esc(m[0])}</span></mark>`
      : `<span class="w${isLearning ? " is-learning" : ""}" data-w="${esc(rawLookup)}" data-k="${k}">${esc(m[0])}</span>`;
    word += esc(attach);
    if (si >= 0 && group && group.id === si) group.html += " " + word;
    else {
      group = { html: word, zh: si >= 0 ? seg[si].zh : (gloss[k] || ""), id: si >= 0 ? si : `w${k}`, phrase: si >= 0 };
      groups.push(group);
    }
    if (rest) {
      if (si >= 0 && next <= seg[si].e) group.html += " " + esc(rest);  // e.g. the "5" in "5 simple exercises"
      else { group = { html: esc(rest), zh: "", id: `x${k}` }; groups.push(group); }
    }
  });
  return groups.map(g => `<span class="ic${g.phrase ? " ic-phrase" : ""}"><span class="ic-en">${g.html}</span>` +
    `<span class="ic-zh"${g.zh ? ` title="${g.phrase ? SOURCE_PHRASE : SOURCE_DICT}"` : ""}>${g.zh ? esc(g.zh) : "&nbsp;"}</span></span>`).join("");
}

// ---- Learner profile: current level, target level and words to stop marking.
// Cached in the browser so pages can mark words immediately; refreshed from the server on every page.
const DEFAULT_BAND_VOCAB = { "0": 0, "1": 300, "2": 800, "2.5": 1100, "3": 1500, "3.5": 1800, "4": 2200, "4.5": 2600,
  "5": 3000, "5.5": 3500, "6": 4000, "6.5": 5000, "7": 6000, "7.5": 7000, "8": 8500, "8.5": 9500, "9": 11000 };
const DEFAULT_CET_VOCAB = { "0": 0, "290": 2000, "350": 3000, "400": 4000, "425": 4500, "450": 4900, "480": 5300,
  "500": 5600, "520": 5900, "550": 6300, "580": 6800, "600": 7200, "650": 8500, "710": 10000 };

function readProfileCache() {
  try { const cached = JSON.parse(localStorage.getItem("profileCache") || "null"); if (cached) return cached; } catch { /* none */ }
  return { track: "cet6", current: null, target: null, vocabSize: null, known: [], mature: [], tests: [] };
}
let studyProfile = readProfileCache();
let knownCache = null;

function setProfile(profile) {
  studyProfile = profile;
  knownCache = null;
  lookedUp.clear();
  if (typeof profile?.hasMdx === "boolean") setMdxAvailable(profile.hasMdx);
  try { localStorage.setItem("profileCache", JSON.stringify(profile)); } catch { /* private mode */ }
  window.dispatchEvent(new Event("profilechange"));
}
async function syncProfile() {
  try {
    const profile = await api("/api/profile");
    if (JSON.stringify(profile) !== JSON.stringify(studyProfile)) setProfile(profile);
  } catch { /* keep the cached one */ }
}
syncProfile();
window.addEventListener("storage", event => {
  if (event.key === "hasMdx") {
    mdxAvailable = readMdxAvailable();
    mdxEntryCache.clear();
    return;
  }
  if (event.key !== "profileCache") return;
  studyProfile = readProfileCache();
  knownCache = null;
  if (typeof studyProfile?.hasMdx === "boolean") mdxAvailable = studyProfile.hasMdx;
  window.dispatchEvent(new Event("profilechange"));
});

function profileTrack(profile = studyProfile) { return profile.track || "cet6"; }
// The exams a track studies: the target list plus the next one up.
const TRACK_SCOPE = { cet4: ["四级", "六级"], cet6: ["六级", "考研"], ielts: ["雅思", "托福", "IELTS", "TOEFL"] };
function noteTags(n) { return n.tags || (n.note ? n.note.split(" / ") : []); }
function scopeTags(n, track = profileTrack()) {
  const scope = TRACK_SCOPE[track] || [];
  const tags = noteTags(n);
  return scope.length ? tags.filter(t => scope.includes(t)) : tags;
}
function bandVocab(score, track = profileTrack()) {
  const table = track === "ielts" ? (studyProfile.bandVocab || DEFAULT_BAND_VOCAB) : (studyProfile.cetVocab || DEFAULT_CET_VOCAB);
  return score === null || score === undefined ? null : table[String(score)] ?? null;
}
function bandLabel(score) { return score === null || score === undefined ? "未设置" : `${score} 分`; }

// Words worth marking lie between what you already know and a little beyond your target:
// lo = your vocabulary (tested, or typical for your current score), hi = typical for the target + 15~20%.
// The server works this out (goals.mark_range); the same rule here covers a profile cached before that.
function markRange(profile = studyProfile) {
  if (profile.markRange) return profile.markRange;
  const track = profileTrack(profile);
  if (track === "ielts") {
    const current = profile.current ?? 5.5;
    const target = profile.target ?? Math.min(9, current + 1.5);
    const lo = profile.vocabSize ?? bandVocab(current, track) ?? 3500;
    const hi = Math.max((bandVocab(target, track) ?? lo) * 1.2, lo + 1500);
    return { lo, hi, perCue: current < 5 ? 3 : 2, current, target };
  }
  const current = profile.current ?? (track === "cet4" ? 350 : 425);
  const target = profile.target ?? (track === "cet4" ? 480 : 550);
  const lo = profile.vocabSize ?? bandVocab(current, track) ?? 4500;
  const hi = Math.max((bandVocab(target, track) ?? lo) * 1.15, lo + 1500);
  return { lo, hi, perCue: current < 425 ? 3 : 2, current, target };
}

function knownWords() {
  return knownCache ||= new Set([...(studyProfile.known || []), ...(studyProfile.mature || [])]);
}

function wordVisible(note, range = markRange()) {
  if (!note) return false;
  if (note.rank === undefined) return true;  // very old data without ranks
  if (knownWords().has(note.en.toLowerCase())) return false;
  const rank = note.rank || (note.exam || note.ielts || note.cet6 || note.cet4 ? 9000 : 0);  // not in the frequency lists: rare
  return rank > range.lo && rank <= range.hi;
}

// Phrase marks always show; word marks are the ones in your range, target-exam words first, then the more
// common ones (the most useful to learn next), a few per sentence.
function visibleMarks(cue, range = markRange()) {
  const marks = cue.marks || [];
  const note = key => cue.notes?.[key] || {};
  const order = key => note(key).rank || 9000;
  const words = [...new Set(marks.filter(m => m.type === "word").map(m => m.key))]
    .filter(key => wordVisible(cue.notes?.[key], range) && scopeTags(note(key)).length > 0)
    .sort((a, b) => order(a) - order(b))
    .slice(0, range.perCue);
  const keep = new Set(words);
  return marks.filter(m => m.type !== "word" || keep.has(m.key));
}

let toastTimer;
// ---- The star used by every 收藏 button, outline when off and solid when saved.
const STAR_PATH = "M12 3.7l2.6 5.3 5.8.85-4.2 4.1 1 5.75L12 17l-5.2 2.7 1-5.75-4.2-4.1 5.8-.85z";
function starSvg(on) {
  const paint = on ? ' fill="currentColor"' : ' fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"';
  return `<svg class="ico-star" viewBox="0 0 24 24" aria-hidden="true"${paint}><path d="${STAR_PATH}"/></svg>`;
}
const UI_ICONS = {
  speak: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/>',
  headphones: '<path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  play: '<polygon points="6 4 20 12 6 20 6 4"/>',
  article: '<path d="M4 6h16M4 12h16M4 18h10"/>',
};
function iconSvg(name) {
  return `<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${UI_ICONS[name] || ""}</svg>`;
}

// ---- 句子收藏: a star next to each sentence in the player's list and the article reader.
const savedSentences = new Map();  // sentence text -> saved id
function showSentenceSaved(btn, on) {
  btn.classList.toggle("saved", on);
  btn.innerHTML = starSvg(on);
  btn.title = on ? "取消收藏这句" : "收藏这句";
}
const sentencesReady = api("/api/sentences").then(list => {
  for (const s of list) savedSentences.set(s.text, s.id);
  // buttons drawn before the list had loaded
  for (const b of document.querySelectorAll("[data-save-sent]")) showSentenceSaved(b, savedSentences.has(b.dataset.text));
}).catch(() => {});
function sentenceButton(text, i) {
  const on = savedSentences.has(text);
  return `<button type="button" class="save-sent${on ? " saved" : ""}" data-save-sent="${i}" data-text="${esc(text)}" title="${on ? "取消收藏这句" : "收藏这句"}">${starSvg(on)}</button>`;
}
async function toggleSentence(btn, payload) {
  const id = savedSentences.get(payload.text);
  try {
    if (id) { await api(`/api/sentences/${id}`, { method: "DELETE" }); savedSentences.delete(payload.text); toast("已取消收藏这句"); }
    else { const s = await api("/api/sentences", { method: "POST", body: payload }); savedSentences.set(payload.text, s.id); toast("已收入「金句摘录」"); }
  } catch (e) { return toast(e.message); }
  showSentenceSaved(btn, savedSentences.has(payload.text));
}

// ---- Word and phrase cards, the lookup popover and 收藏: shared by the player and the article reader.
// Each page has a <div class="pop" id="pop"> and passes the sentence (cue) a card belongs to.
const savedWords = new Set();  // lower-case English of everything in 收藏词句
const learningVocab = new Map(); // lower-case English -> vocab item (status !== "known")
const lookedUp = new Map();    // "w:word" → card for a word looked up in the dictionary
const mdxEntryCache = new Map(); // `${surface}\0${lemma}` -> cached MDX entries
let mdxAvailable = readMdxAvailable();
let activePopState = null;

function readMdxAvailable() {
  try {
    const stored = localStorage.getItem("hasMdx");
    if (stored === "1") return true;
    if (stored === "0") return false;
  } catch {}
  return typeof studyProfile?.hasMdx === "boolean" ? studyProfile.hasMdx : null;
}

function setMdxAvailable(on) {
  const next = Boolean(on);
  if (mdxAvailable !== next) mdxEntryCache.clear();
  mdxAvailable = next;
  try { localStorage.setItem("hasMdx", next ? "1" : "0"); } catch {}
}

async function loadSavedWords() {
  // ★ shows for words being learned; a word only marked 认识 is not "saved"
  try {
    const vocab = await api("/api/vocab");
    savedWords.clear();
    learningVocab.clear();
    for (const v of vocab) {
      if (v.status === "learning") {
        const k = v.en.toLowerCase();
        savedWords.add(k);
        learningVocab.set(k, v);
      }
    }
  } catch { /* keep the last known state */ }
}

function saveKey(n) { return (n.type === "phrase" ? "p:" : "w:") + n.en; }

function readMdxLangMode() {
  try { return localStorage.getItem("mdxLangMode") === "en" ? "en" : "bilingual"; }
  catch { return "bilingual"; }
}
let mdxLangMode = readMdxLangMode();
function setMdxLangMode(mode) {
  mdxLangMode = mode === "en" ? "en" : "bilingual";
  try { localStorage.setItem("mdxLangMode", mdxLangMode); } catch {}
}

function shortDictName(name) {
  const raw = String(name || "").trim();
  if (!raw) return "本地词典";
  if (/朗文|LDOCE/i.test(raw)) return "朗文 LDOCE";
  if (/牛津|OALD|Oxford/i.test(raw)) return "牛津 OALD";
  if (/柯林斯|Collins|COBUILD/i.test(raw)) return "柯林斯";
  if (/剑桥|Cambridge|CALD/i.test(raw)) return "剑桥 CALD";
  if (/麦克米伦|Macmillan/i.test(raw)) return "麦克米伦";
  if (/韦氏|Merriam|Webster/i.test(raw)) return "韦氏词典";
  if (/美国传统|AHD/i.test(raw)) return "美国传统";
  return raw.length > 12 ? raw.slice(0, 11) + "…" : raw;
}

function normalizeHeadword(s) {
  return String(s || "").replace(/[¹²³⁴⁵⁶⁷⁸⁹⁰∙·•\s]/g, "").toLowerCase();
}

function normalizeIpa(s) {
  return String(s || "")
    .replace(/[\/\[\]\sˈˌ'ː:∙·]/g, "")
    .replace(/ә/g, "ə")
    .replace(/ɚ/g, "ə")
    .replace(/ɝ/g, "ɜ")
    .replace(/ɛ/g, "e")
    .replace(/i/g, "ɪ")
    .replace(/u/g, "ʊ")
    .replace(/g/g, "ɡ")
    .toLowerCase();
}

function equivalentPhonetic(outerPhon, mdxPhon) {
  const outNorm = normalizeIpa(outerPhon);
  if (!outNorm || !mdxPhon) return false;
  return String(mdxPhon).split(/[;,]/).some(part => {
    const p = normalizeIpa(part);
    return p && p === outNorm;
  });
}

function mdxToggleSectionHtml(n, bare) {
  if (!bare) return "";
  const hasMdx = n.hasMdx ?? (n.mdx?.length ? true : mdxAvailable);
  if (!hasMdx) return "";
  return `<div class="mdx-section" data-mdx-section>
    <div class="mdx-toggle-row">
      <button type="button" class="mdx-toggle-btn" data-mdx-toggle aria-expanded="false">
        <span class="mdx-toggle-label">英英释义</span>
        <span class="mdx-toggle-chevron" aria-hidden="true">▾</span>
      </button>
      <div class="mdx-header-tools" data-mdx-tools hidden></div>
    </div>
    <div class="mdx-panel" data-mdx-panel hidden></div>
  </div>`;
}

function estimateMdxFrameHeight(html, mode = "bilingual", hideHead = false, hidePhon = false) {
  let probe = String(html || "");
  if (hideHead && hidePhon) {
    probe = probe.replace(/<div[^>]*class="[^"]*ldoce-head-primary[^"]*"[^>]*>[\s\S]*?<\/div>/gi, "");
  }
  let closedFolds = 0;
  probe = probe.replace(/<details\b(?![^>]*\bopen\b)[^>]*>([\s\S]*?)<\/details>/gi, (_all, inner) => {
    closedFolds++;
    const sumMatch = /<summary\b[^>]*>([\s\S]*?)<\/summary>/i.exec(inner);
    return sumMatch ? `<summary>${sumMatch[1]}</summary>` : "";
  });
  if (mode === "en") {
    probe = probe.replace(/<([a-z]+)[^>]*data-mdx-cn="1"[^>]*>[\s\S]*?<\/\1>/gi, "");
  } else {
    probe = probe.replace(/<([a-z]+)[^>]*data-mdx-en="1"[^>]*>[\s\S]*?<\/\1>/gi, "");
  }
  const textLen = probe.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().length;
  const senses = (probe.match(/class="ldoce-sense"/g) || []).length;
  const auxRows = (probe.match(/class="ldoce-sense-aux"/g) || []).length;
  const items = (probe.match(/class="ldoce-(?:pattern|example)-item"/g) || []).length;
  const defs = (probe.match(/class="ldoce-(?:def|cn-def|subsense|gram-cue|xref|note|pos-row)"/g) || []).length;
  const genericBlocks = (probe.match(/<(?:br|p|div|li|tr|hr)\b/gi) || []).length;
  const standaloneFolds = Math.max(0, closedFolds - auxRows * 2);
  const estLines = Math.ceil(textLen / 46) + (senses ? senses * 0.75 + items * 0.45 + defs * 0.3 + auxRows * 0.65 + standaloneFolds * 0.55 : genericBlocks * 0.65);
  const rawHeight = Math.round(24 + estLines * 22);
  const maxAvail = Math.max(180, Math.min(460, (window.innerHeight || 720) - 230));
  return Math.max(96, Math.min(maxAvail, rawHeight));
}

// Attaches one sandboxed <iframe> per MDX entry inside the panel container.
// Dictionary HTML is untrusted content from a user-imported file: never merged into the
// trusted DOM via innerHTML. Using srcdoc via the DOM avoids a second layer of HTML escaping,
// and the empty `sandbox` attribute blocks scripts, forms, and top-level navigation.
function mountMdxFrames(container, mdx, note = null) {
  const slot = container.querySelector("[data-mdx-panel]") || container.querySelector("[data-mdx-entries]");
  if (!slot) return;
  const tools = container.querySelector("[data-mdx-tools]");
  if (activePopState && container === $("#pop")) {
    activePopState.entries = mdx;
    if (note) activePopState.note = note;
  }
  if (!mdx || !mdx.length) {
    if (tools) { tools.hidden = true; tools.replaceChildren(); }
    const empty = document.createElement("div");
    empty.className = "mdx-empty";
    empty.textContent = "本地词典未收录该词条";
    slot.replaceChildren(empty);
    return;
  }

  const groups = [];
  const byDict = new Map();
  for (const e of mdx) {
    const dictKey = e.dictionaryId || e.dictionaryName || "dict";
    let group = byDict.get(dictKey);
    if (!group) {
      group = { key: dictKey, name: e.dictionaryName || "本地词典", entries: [] };
      byDict.set(dictKey, group);
      groups.push(group);
    }
    group.entries.push(e);
  }

  const baseWord = (note?.en || "").trim();
  const baseLower = baseWord.toLowerCase();
  const hasCn = mdx.some(e => /data-mdx-cn="1"/.test(e.html || ""));

  if (tools) {
    const toolNodes = [];
    if (groups.length === 1) {
      const single = groups[0];
      const firstHitKey = (single.entries[0]?.keyText || "").trim();
      if (firstHitKey && (!baseLower || firstHitKey.toLowerCase() !== baseLower)) {
        const badge = document.createElement("span");
        badge.className = "mdx-headword-badge";
        badge.textContent = `词条：${firstHitKey}`;
        toolNodes.push(badge);
      }
      const dictLabel = document.createElement("span");
      dictLabel.className = "mdx-dict-name";
      dictLabel.title = single.name;
      dictLabel.textContent = shortDictName(single.name);
      toolNodes.push(dictLabel);
    }
    if (hasCn) {
      const sw = document.createElement("div");
      sw.className = "mdx-lang-switch";
      sw.setAttribute("role", "group");
      sw.setAttribute("aria-label", "释义语言");
      [["en", "英英"], ["bilingual", "双解"]].forEach(([modeKey, label]) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `mdx-lang-btn${mdxLangMode === modeKey ? " is-active" : ""}`;
        btn.dataset.mdxLang = modeKey;
        btn.setAttribute("aria-pressed", mdxLangMode === modeKey ? "true" : "false");
        btn.textContent = label;
        sw.appendChild(btn);
      });
      toolNodes.push(sw);
    }
    tools.replaceChildren(...toolNodes);
    tools.hidden = toolNodes.length === 0;
  }

  const dark = document.documentElement.dataset.theme === "dark"
    || (document.documentElement.dataset.theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  const themeRoot = document.body?.dataset?.eyecare === "1" ? document.body : document.documentElement;
  const cs = getComputedStyle(themeRoot);
  const cssVar = (name, fallback) => cs.getPropertyValue(name).trim() || fallback;
  const bg = cssVar("--surface", dark ? "#302F29" : "#FFFFFF");
  const fg = cssVar("--text", dark ? "#EAE7DD" : "#292923");
  const muted = cssVar("--muted", dark ? "#AAA69A" : "#626159");
  const border = cssVar("--border", dark ? "#48463D" : "#D4D0C4");
  const accent = cssVar("--accent", dark ? "#C1AD8B" : "#6E5B42");
  const fontFamily = cssVar("--font", '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "PingFang TC", "Microsoft YaHei", sans-serif');

  const nodes = [];
  if (groups.length > 1) {
    const tabs = document.createElement("div");
    tabs.className = "mdx-tabs";
    tabs.setAttribute("role", "tablist");
    groups.forEach((g, idx) => {
      const tab = document.createElement("button");
      tab.type = "button";
      tab.className = `mdx-tab${idx === 0 ? " is-active" : ""}`;
      tab.dataset.mdxTab = String(idx);
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", idx === 0 ? "true" : "false");
      tab.title = g.name;
      tab.textContent = shortDictName(g.name);
      tabs.appendChild(tab);
    });
    nodes.push(tabs);
  }

  const panes = document.createElement("div");
  panes.className = "mdx-entries";
  panes.setAttribute("data-mdx-entries", "");

  groups.forEach((g, idx) => {
    const pane = document.createElement("div");
    pane.className = "mdx-dict-pane";
    pane.dataset.mdxPane = String(idx);
    pane.hidden = idx !== 0;

    g.entries.forEach(e => {
      const wrap = document.createElement("div");
      wrap.className = "mdx-entry";

      const hitKey = (e.keyText || "").trim();
      const showEntryMeta = groups.length > 1 || (g.entries.length > 1 && hitKey && baseLower && hitKey.toLowerCase() !== baseLower);
      if (showEntryMeta) {
        const meta = document.createElement("div");
        meta.className = "mdx-entry-meta";
        const nameEl = document.createElement("span");
        nameEl.className = "mdx-dict-name";
        nameEl.title = e.dictionaryName || g.name;
        nameEl.textContent = shortDictName(e.dictionaryName || g.name);
        meta.appendChild(nameEl);
        if (hitKey && (!baseLower || hitKey.toLowerCase() !== baseLower)) {
          const badge = document.createElement("span");
          badge.className = "mdx-headword-badge";
          badge.textContent = `词条：${hitKey}`;
          meta.appendChild(badge);
        }
        wrap.appendChild(meta);
      }

      const headMatch = /data-mdx-headword="([^"]*)"/.exec(e.html || "");
      const phonMatch = /data-mdx-phonetic="([^"]*)"/.exec(e.html || "");
      const mdxHead = headMatch ? headMatch[1] : "";
      const mdxPhon = phonMatch ? phonMatch[1] : "";
      const hideHead = Boolean(mdxHead && baseWord && normalizeHeadword(mdxHead) === normalizeHeadword(baseWord));
      const hidePhon = Boolean(hideHead && note?.phonetic && equivalentPhonetic(note.phonetic, mdxPhon));

      const frame = document.createElement("iframe");
      frame.className = "mdx-frame";
      frame.title = e.dictionaryName || g.name;
      frame.setAttribute("sandbox", "");
      frame.setAttribute("referrerpolicy", "no-referrer");
      frame.style.height = `${estimateMdxFrameHeight(e.html, mdxLangMode, hideHead, hidePhon)}px`;
      frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8">
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:;">
        <style>
          :root {
            color-scheme: ${dark ? "dark" : "light"};
            --mdx-bg: ${bg};
            --mdx-fg: ${fg};
            --mdx-secondary: color-mix(in srgb, ${fg} 78%, ${muted});
            --mdx-muted: ${muted};
            --mdx-border: ${border};
            --mdx-accent: ${accent};
            --mdx-font: ${fontFamily};
          }
          html, body {
            margin: 0;
            padding: 4px 2px 6px 0;
            font-family: var(--mdx-font);
            font-size: 15px;
            font-weight: 400;
            line-height: 1.65;
            color: var(--mdx-fg);
            background: var(--mdx-bg);
            overflow-x: hidden;
            overflow-y: auto;
            overflow-wrap: anywhere;
            scrollbar-width: thin;
            scrollbar-color: var(--mdx-border) transparent;
          }
          ::-webkit-scrollbar { width: 5px; height: 5px; }
          ::-webkit-scrollbar-track { background: transparent; }
          ::-webkit-scrollbar-thumb { background: var(--mdx-border); border-radius: 999px; }
          * { max-width: 100%; box-sizing: border-box; }
          p, div { margin-block: 0.2em; }
          hr { border: 0 !important; border-top: 1px solid var(--mdx-border) !important; height: 0 !important; margin: 10px 0 !important; }
          a[href] { color: var(--mdx-accent); text-decoration: underline; text-underline-offset: 2px; }
          a:not([href]) { color: var(--mdx-muted) !important; text-decoration: none !important; cursor: default !important; }
          body[data-mdx-mode="en"] [data-mdx-cn="1"] { display: none !important; }
          body[data-mdx-mode="bilingual"] [data-mdx-en="1"] { display: none !important; }
          body[data-hide-head="1"] .ldoce-head-word { display: none !important; }
          body[data-hide-head="1"][data-hide-phonetic="1"] .ldoce-head { display: none !important; }
          .ldoce-head { margin: 0 0 6px; font-size: 13.5px; color: var(--mdx-muted); }
          .ldoce-head-word { margin-right: 6px; font-weight: 600; color: var(--mdx-fg); }
          .ldoce-head-phon { color: var(--mdx-muted); }
          .ldoce-pos-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px; margin: 2px 0 8px; font-size: 13px; color: var(--mdx-muted); }
          .ldoce-pos { font-style: italic; font-weight: 600; color: var(--mdx-accent); }
          .ldoce-phrv { font-weight: 600; color: var(--mdx-accent); }
          .ldoce-pos-extra { font-size: 13px; color: var(--mdx-muted); }
          .ldoce-sense { display: grid; grid-template-columns: 24px minmax(0, 1fr); column-gap: 6px; align-items: baseline; }
          .ldoce-sense + .ldoce-sense { margin-top: 13px; padding-top: 12px; border-top: 1px solid color-mix(in srgb, var(--mdx-border) 72%, transparent); }
          .ldoce-sense + .ldoce-pos-row { margin-top: 15px; padding-top: 10px; border-top: 1px solid var(--mdx-border); }
          .ldoce-sense-num-col { text-align: right; }
          .ldoce-sense-num { font-size: 14px; font-weight: 600; color: var(--mdx-accent); font-variant-numeric: tabular-nums; }
          .ldoce-sense-body { min-width: 0; }
          .ldoce-sense-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 6px; font-size: 15px; font-weight: 600; line-height: 1.45; color: var(--mdx-fg); }
          .ldoce-sense-head.is-inline { display: inline; margin-right: 4px; }
          .ldoce-signpost, .ldoce-sense-phrase { font-size: 15px; font-weight: 600; color: var(--mdx-fg); }
          .ldoce-signpost-cn { font-size: 12.5px; font-weight: 400; color: var(--mdx-muted); }
          .ldoce-gram { font-size: 12.5px; font-weight: 500; font-style: normal; color: var(--mdx-accent); opacity: .9; }
          .ldoce-def { margin-top: 3px; font-size: 15px; font-weight: 400; line-height: 1.62; color: var(--mdx-fg); }
          .ldoce-def.is-inline { display: inline; margin-top: 0; }
          .ldoce-cn-def { margin-top: 4px; font-size: 13px; line-height: 1.5; color: var(--mdx-secondary); }
          .ldoce-subsense + .ldoce-cn-def { margin-top: 2px; padding-left: 18px; }
          .ldoce-subsense { display: flex; align-items: baseline; gap: 6px; margin-top: 6px; font-size: 14.5px; line-height: 1.58; color: var(--mdx-fg); }
          .ldoce-subsense-num { flex: 0 0 auto; font-size: 13.5px; font-weight: 600; color: var(--mdx-accent); }
          .ldoce-subsense-body { min-width: 0; flex: 1 1 auto; }
          .ldoce-gram-cue { margin-top: 5px; font-size: 13px; line-height: 1.5; color: var(--mdx-secondary); }
          .ldoce-gram-cue-mark { margin-right: 4px; color: var(--mdx-accent); }
          .ldoce-line { margin-top: 5px; font-size: 14px; line-height: 1.55; color: var(--mdx-fg); }
          .ldoce-note { margin-top: 6px; padding: 4px 9px; border-left: 2px solid var(--mdx-accent); font-size: 13px; line-height: 1.55; color: var(--mdx-secondary); }
          .ldoce-note-mark { margin-right: 4px; font-weight: 600; color: var(--mdx-accent); }
          .ldoce-sense-aux { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 4px 14px; margin-top: 7px; }
          .ldoce-sense-aux > .ldoce-fold { margin-top: 0; flex: 0 0 auto; }
          .ldoce-sense-aux > .ldoce-fold[open] { flex: 1 0 100%; width: 100%; }
          .ldoce-fold { margin-top: 6px; }
          .ldoce-fold:not([open]) > :not(summary) { display: none; }
          .ldoce-fold-summary { cursor: pointer; padding: 1px 0; font-size: 12.5px; font-weight: 500; color: var(--mdx-muted); user-select: none; border-radius: 3px; }
          .ldoce-fold-summary::marker { color: var(--mdx-muted); font-size: 10px; }
          .ldoce-fold[open] > .ldoce-fold-summary { color: var(--mdx-secondary); font-weight: 600; }
          .ldoce-fold[open] > .ldoce-fold-summary::marker { color: var(--mdx-accent); }
          .ldoce-fold-summary:hover { color: var(--mdx-fg); }
          .ldoce-fold-summary:focus-visible { outline: 2px solid var(--mdx-accent); outline-offset: 2px; }
          .ldoce-fold-count { margin-left: 3px; font-size: 12px; font-weight: 400; color: var(--mdx-muted); font-variant-numeric: tabular-nums; }
          .ldoce-fold[open] > .ldoce-example-list,
          .ldoce-fold[open] > .ldoce-pattern-list,
          .ldoce-fold[open] > .ldoce-xref-list { margin-top: 6px; padding-left: 10px; border-left: 2px solid var(--mdx-border); }
          .ldoce-example-list { display: grid; gap: 6px; }
          .ldoce-ex-group { display: grid; gap: 5px; }
          .ldoce-ex-group + .ldoce-ex-group { margin-top: 4px; padding-top: 5px; border-top: 1px dashed color-mix(in srgb, var(--mdx-border) 65%, transparent); }
          .ldoce-ex-context { font-size: 12.5px; font-weight: 600; color: var(--mdx-accent); }
          .ldoce-pattern-list { display: grid; gap: 7px; }
          .ldoce-pattern-en { font-size: 13.5px; font-weight: 500; line-height: 1.5; color: var(--mdx-accent); }
          .ldoce-pattern-note { margin-left: 4px; font-size: 12.5px; font-weight: 400; color: var(--mdx-muted); }
          .ldoce-pattern-cn { margin-top: 1px; font-size: 12.5px; line-height: 1.48; color: var(--mdx-muted); }
          .ldoce-pattern-examples { display: grid; gap: 4px; margin-top: 4px; padding-left: 9px; border-left: 1px solid color-mix(in srgb, var(--mdx-border) 80%, transparent); }
          .ldoce-example-en { font-size: 13.5px; font-weight: 400; line-height: 1.55; color: var(--mdx-secondary); }
          .ldoce-example-en b, .ldoce-example-en strong { font-weight: 600; color: var(--mdx-fg); }
          .ldoce-example-cn { margin-top: 1px; font-size: 12.5px; line-height: 1.48; color: var(--mdx-muted); }
          .ldoce-xref-list { display: grid; gap: 4px; }
          .ldoce-xref { font-size: 13px; line-height: 1.5; color: var(--mdx-muted); }
          .ldoce-xref-arrow { margin-right: 3px; color: var(--mdx-muted); }
          .ldoce-xref-tag { margin-right: 4px; font-size: 11px; font-weight: 600; letter-spacing: .04em; color: var(--mdx-muted); }
          .ldoce-xref a { color: var(--mdx-accent) !important; text-decoration: underline !important; text-underline-offset: 2px; text-transform: lowercase; }
          .ldoce-box-title { margin-top: 14px; padding-top: 10px; border-top: 1px solid var(--mdx-border); font-size: 11.5px; font-weight: 600; letter-spacing: .06em; color: var(--mdx-accent); }
          .ldoce-note { margin-top: 6px; padding: 4px 9px; border-left: 2px solid var(--mdx-accent); font-size: 13px; line-height: 1.55; color: var(--mdx-secondary); }
          .ldoce-note-mark { margin-right: 4px; font-weight: 600; color: var(--mdx-accent); }
          .mdx-ipa { font-family: "Charis SIL", "Doulos SIL", "Gentium Plus", "Lucida Sans Unicode", "Segoe UI", "DejaVu Sans", sans-serif; font-style: normal; letter-spacing: 0.01em; }
          .mdx-c-accent, .mdx-c-pos { color: var(--mdx-accent) !important; }
          .mdx-c-pos { font-weight: 600; }
          .mdx-c-phonetic, .mdx-c-gram { color: var(--mdx-secondary) !important; }
          .mdx-c-cn, .mdx-c-muted, span.muted, .pron { color: var(--mdx-muted) !important; }
          img { height: auto; border-radius: 4px; vertical-align: middle; }
          table { border-collapse: collapse; width: 100%; font-size: 12.5px; }
          td, th { border: 1px solid var(--mdx-border); padding: 4px 6px; }
        </style></head><body data-mdx-mode="${mdxLangMode}" data-hide-head="${hideHead ? "1" : "0"}" data-hide-phonetic="${hidePhon ? "1" : "0"}">${e.html}</body></html>`;
      wrap.appendChild(frame);
      pane.appendChild(wrap);
    });
    panes.appendChild(pane);
  });

  nodes.push(panes);
  slot.replaceChildren(...nodes);
}

function noteHtml(n, cueIndex, { bare = false, k = null } = {}) {
  const lower = n.en.toLowerCase();
  const isSaved = savedWords.has(lower);
  const learningItem = learningVocab.get(lower);
  const reps = learningItem?.srs?.reps || 0;
  const learningMeta = learningItem
    ? `<div class="learning-meta">在学词 · ${reps > 0 ? `已复习 ${reps} 次` : "待复习"}</div>`
    : "";
  return `<div class="note ${n.type}"${bare ? ' style="border:0;padding:0"' : ""}>
    <div class="h"><b>${esc(n.en)}</b>${n.phonetic ? `<span class="ph">/${esc(n.phonetic)}/</span>` : ""}
      <span class="badge ${n.type}">${n.type === "phrase" ? "重点短语" : "查词"}</span>
      <span class="act">
        <button class="iconbtn" data-speak="${esc(n.en)}" title="发音">🔊</button>
        ${n.type === "word" && !n.lookup ? `<button class="iconbtn" data-known="${esc(n.lemma || n.en)}" title="以后不再标出这个词">✓ 认识</button>` : ""}
        <button class="iconbtn ${isSaved ? "saved" : ""}" data-save="${esc(saveKey(n))}" data-cue="${cueIndex}" data-label="收藏" data-label-on="已收藏"${k === null ? "" : ` data-k="${k}"`}>${starSvg(isSaved)}<span>${isSaved ? "已收藏" : "收藏"}</span></button>
      </span></div>
    <div class="zh">${formatMeaningHtml(n.zh || "（词典里没有找到）")}</div>
    ${learningMeta}
    ${(() => { const tags = scopeTags(n); return tags.length ? `<div class="tagrow">${tags.map(t => `<span class="exam-tag" data-tag="${esc(t)}">${esc(t)}</span>`).join("")}</div>` : ""; })()}
    ${mdxToggleSectionHtml(n, bare)}
  </div>`;
}

async function lookupNote(word) {
  const info = await api(`/api/lookup?w=${encodeURIComponent(word)}&mdx=0`);
  if (typeof info.hasMdx === "boolean") setMdxAvailable(info.hasMdx);
  const n = {
    type: "word",
    lookup: true,
    surface: word,
    en: info.en || word,
    zh: info.zh || "",
    phonetic: info.phonetic || "",
    note: "",
    tags: info.tags || [],
    hasMdx: typeof info.hasMdx === "boolean" ? info.hasMdx : mdxAvailable,
    mdx: [],
  };
  lookedUp.set(saveKey(n), n);
  return n;
}

// Recomputes the popover's on-screen position against `anchor`, used both when it is first
// shown and after expanding/collapsing MDX entries changes its width or height.
function repositionPop(anchor) {
  const pop = $("#pop");
  if (!pop || !pop.classList.contains("show") || !anchor) return;
  const r = anchor.getBoundingClientRect();
  const pw = pop.offsetWidth, ph = pop.offsetHeight;
  const margin = 12;
  const x = Math.min(Math.max(margin, r.left + r.width / 2 - pw / 2), Math.max(margin, innerWidth - pw - margin));
  let y = r.bottom + 8;
  if (y + ph > innerHeight - 8) y = r.top - ph - 8;
  pop.style.left = x + "px"; pop.style.top = Math.max(8, y) + "px";
}
function showPop(anchor, html, mdx = null, note = null) {
  const pop = $("#pop");
  pop.classList.remove("pop-expanded");
  pop.innerHTML = html;
  activePopState = { anchor, note, seq: wordCardSeq, expanded: false };
  if (mdx && mdx.length) {
    const panel = pop.querySelector("[data-mdx-panel]");
    const btn = pop.querySelector("[data-mdx-toggle]");
    if (panel && btn) {
      panel.hidden = false;
      pop.classList.add("pop-expanded");
      btn.setAttribute("aria-expanded", "true");
      const label = btn.querySelector(".mdx-toggle-label");
      const chev = btn.querySelector(".mdx-toggle-chevron");
      if (label) label.textContent = "收起英英释义";
      if (chev) chev.textContent = "▴";
      activePopState.expanded = true;
    }
    mountMdxFrames(pop, mdx, note);
  }
  pop.classList.add("show");
  repositionPop(anchor);
}
function hidePop() {
  wordCardSeq++;
  activePopState = null;
  $("#pop")?.classList.remove("show", "pop-expanded");
}

function updateMdxToggleUi(btn, expanded, loading = false) {
  btn.setAttribute("aria-expanded", expanded ? "true" : "false");
  btn.classList.toggle("is-loading", loading);
  const label = btn.querySelector(".mdx-toggle-label");
  const chev = btn.querySelector(".mdx-toggle-chevron");
  if (label) label.textContent = expanded ? "收起英英释义" : "英英释义";
  if (chev) chev.textContent = expanded ? "▴" : "▾";
}

async function toggleMdxPanel(btn) {
  const pop = $("#pop");
  if (!pop || !activePopState) return;
  const state = activePopState;
  const panel = pop.querySelector("[data-mdx-panel]");
  if (!panel) return;

  if (state.expanded) {
    state.expanded = false;
    pop.classList.remove("pop-expanded");
    panel.hidden = true;
    const tools = pop.querySelector("[data-mdx-tools]");
    if (tools) tools.hidden = true;
    updateMdxToggleUi(btn, false, false);
    repositionPop(state.anchor);
    return;
  }

  state.expanded = true;
  pop.classList.add("pop-expanded");
  panel.hidden = false;
  updateMdxToggleUi(btn, true, false);

  const fallbackText = pop.querySelector(".h b")?.textContent?.trim() || "";
  const note = state.note || { en: fallbackText };
  const primary = (note.surface || note.en || fallbackText).trim();
  const lemma = (note.en || note.lemma || primary).trim();
  const cacheKey = `${primary.toLowerCase()}\0${lemma.toLowerCase()}`;

  if (mdxEntryCache.has(cacheKey)) {
    mountMdxFrames(pop, mdxEntryCache.get(cacheKey), note);
    repositionPop(state.anchor);
    return;
  }

  updateMdxToggleUi(btn, true, true);
  const loadingEl = document.createElement("div");
  loadingEl.className = "mdx-status";
  loadingEl.textContent = "正在查询本地词典…";
  panel.replaceChildren(loadingEl);
  repositionPop(state.anchor);

  const seq = state.seq;
  try {
    const info = await api(`/api/lookup?w=${encodeURIComponent(primary)}&mdx=1&fallback=${encodeURIComponent(lemma)}`);
    if (seq !== wordCardSeq || activePopState !== state || !pop.classList.contains("show")) return;
    if (typeof info?.hasMdx === "boolean") setMdxAvailable(info.hasMdx);
    const entries = Array.isArray(info?.mdx) ? info.mdx : [];
    mdxEntryCache.set(cacheKey, entries);
    updateMdxToggleUi(btn, true, false);
    if (state.expanded) {
      mountMdxFrames(pop, entries, note);
      repositionPop(state.anchor);
    }
  } catch {
    if (seq !== wordCardSeq || activePopState !== state || !pop.classList.contains("show")) return;
    updateMdxToggleUi(btn, true, false);
    if (state.expanded) {
      const errEl = document.createElement("div");
      errEl.className = "mdx-empty";
      errEl.textContent = "查询本地词典失败，请稍后重试";
      panel.replaceChildren(errEl);
      repositionPop(state.anchor);
    }
  }
}

document.addEventListener("click", event => {
  const toggleBtn = event.target.closest?.("[data-mdx-toggle]");
  if (toggleBtn && $("#pop")?.contains(toggleBtn)) {
    event.stopPropagation();
    event.preventDefault();
    toggleMdxPanel(toggleBtn);
    return;
  }
  const langBtn = event.target.closest?.("[data-mdx-lang]");
  if (langBtn && $("#pop")?.contains(langBtn)) {
    event.stopPropagation();
    event.preventDefault();
    const pop = $("#pop");
    const nextMode = langBtn.dataset.mdxLang;
    if (nextMode !== mdxLangMode && activePopState?.entries) {
      const activeIdx = pop.querySelector(".mdx-tab.is-active")?.dataset.mdxTab || "0";
      setMdxLangMode(nextMode);
      mountMdxFrames(pop, activePopState.entries, activePopState.note);
      if (activeIdx !== "0") {
        for (const b of pop.querySelectorAll("[data-mdx-tab]")) {
          const active = b.dataset.mdxTab === activeIdx;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        }
        for (const pane of pop.querySelectorAll("[data-mdx-pane]")) {
          pane.hidden = pane.dataset.mdxPane !== activeIdx;
        }
      }
      if (activePopState?.anchor) repositionPop(activePopState.anchor);
    }
    return;
  }
  const tabBtn = event.target.closest?.("[data-mdx-tab]");
  if (tabBtn && $("#pop")?.contains(tabBtn)) {
    event.stopPropagation();
    event.preventDefault();
    const pop = $("#pop");
    const idx = tabBtn.dataset.mdxTab;
    for (const b of pop.querySelectorAll("[data-mdx-tab]")) {
      const active = b.dataset.mdxTab === idx;
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    }
    for (const pane of pop.querySelectorAll("[data-mdx-pane]")) {
      pane.hidden = pane.dataset.mdxPane !== idx;
    }
    if (activePopState?.anchor) repositionPop(activePopState.anchor);
  }
}, true);

// Card for a clicked word: always opens in compact concise mode (zero MDX I/O).
// Local MDX entries are fetched on demand only when the user clicks "英英释义".
let wordCardSeq = 0;
async function showWordCard(target, cue) {
  const seq = ++wordCardSeq;
  const isMark = target.tagName === "MARK";
  let n;
  if (isMark) {
    const base = cue.notes?.[target.dataset.key];
    if (!base) return;
    const rawSurface = base.type === "word" ? target.textContent.replace(/\s+/g, " ").trim() : "";
    n = rawSurface && rawSurface.toLowerCase() !== (base.en || "").toLowerCase()
      ? { ...base, surface: rawSurface }
      : base;
  } else {
    n = await lookupNote(target.dataset.w);
  }
  if (seq !== wordCardSeq) return;
  if (!n) return;
  showPop(target, noteHtml(n, cue.i, { bare: true, k: target.dataset.k ?? null }), null, n);
}

// Character ranges of the saved word/phrase in its sentence: the marked phrase (possibly split, as in
// "pick it up"), or the clicked word (data-k counts words the same way as renderMarked).
function savedSpans(cue, key, btn) {
  const marked = (cue.marks || []).filter(m => m.key === key).map(m => [m.s, m.e]);
  if (marked.length) return marked;
  const match = btn.dataset.k === undefined ? null : [...cue.text.matchAll(WORD_RE)][+btn.dataset.k];
  if (match) return [[match.index, match.index + match[0].length]];
  const word = key.slice(2).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const found = new RegExp(`(?<![A-Za-z])${word}(?![A-Za-z])`, "i").exec(cue.text);
  return found ? [[found.index, found.index + found[0].length]] : [];
}

// ✓ 认识: stop marking this word everywhere. Capture phase, so the page's own click handlers don't run.
document.addEventListener("click", async event => {
  const btn = event.target.closest?.("[data-known]");
  if (!btn) return;
  event.stopPropagation();
  event.preventDefault();
  try {
    setProfile(await api("/api/known", { method: "POST", body: { en: btn.dataset.known, known: true } }));
    hidePop();
    toast(`以后不再标出 ${btn.dataset.known}`);
  } catch (error) {
    toast(error.message);
  }
}, true);

// ☆ 收藏 / ★ 已收藏. `source` says where it came from: {videoId, time} or {articleId, sentenceIndex}.
const savingWords = new Set();
async function toggleSaved(btn, cue, source, entry = null) {
  const key = btn.dataset.save;
  const n = entry || cue.notes?.[key] || lookedUp.get(key) || await lookupNote(key.slice(2));
  const k = n.en.toLowerCase();
  if (savingWords.has(k)) return;
  savingWords.add(k);
  try {
    if (savedWords.has(k)) {
      await api(`/api/vocab/${encodeURIComponent(k)}`, { method: "DELETE" });
      savedWords.delete(k); learningVocab.delete(k); toast("已取消收藏");
    } else {
      await api("/api/vocab", { method: "POST", body: { ...n, key, sentence: cue.text, sentenceZh: cue.zh, spans: savedSpans(cue, key, btn), ...source } });
      savedWords.add(k);
      learningVocab.set(k, { ...n, status: "learning", srs: learningVocab.get(k)?.srs || null });
      toast("已收藏");
    }
    const on = savedWords.has(k);
    for (const b of $$("[data-save]")) {
      if (b.dataset.save.slice(2).toLowerCase() !== k) continue;
      b.classList.toggle("saved", on);
      b.setAttribute("aria-pressed", on);
      const title = on ? b.dataset.titleOn : b.dataset.title;
      if (title) { b.title = title; b.setAttribute("aria-label", title); }
      b.innerHTML = starSvg(on) + (b.dataset.label ? `<span>${on ? b.dataset.labelOn || b.dataset.label : b.dataset.label}</span>` : "");
    }
  } finally {
    savingWords.delete(k);
  }
}

// How the Chinese was made, e.g. "DeepSeek V4.1 Flash 短语对照" or "本地翻译". `model` is empty for
// videos translated before the model name was recorded.
const MODEL_NAMES = { "deepseek-flash": "DeepSeek V4.1 Flash", "deepseek-v4-flash": "DeepSeek V4.1 Flash", "deepseek-v4-pro": "DeepSeek V4 Pro" };
function translationLabel(translator, model, aligned) {
  if (translator === "none") return "英文释义";  // English-only learners: nothing is translated
  if (!translator || translator === "local") return "本地翻译（整句，点单词查词典）";
  const name = MODEL_NAMES[model] || model || "API";
  return `${name} ${aligned ? "短语对照 · 其余单词用词典释义" : "翻译"}${translator === "api+local" ? "（部分改用本地）" : ""}`;
}

// Study time for the daily plan ("listen" in the player, "read" in articles). On page exit a beacon is used,
// because a normal request may be cancelled while the page closes.
function logStudyTime(kind, seconds, leaving = false) {
  seconds = Math.min(120, Math.round(seconds));
  if (seconds < 1) return;
  const body = { kind, seconds };
  if (leaving && navigator.sendBeacon) {
    navigator.sendBeacon("/api/activity", new Blob([JSON.stringify(body)], { type: "application/json" }));
  } else {
    api("/api/activity", { method: "POST", body }).catch(() => { /* not important enough to bother the user */ });
  }
}

// ---- Learner language (母语): the language translations and meanings are made in
let languageInfo = null;
async function loadLanguage() {
  if (!languageInfo) {
    try { languageInfo = await api("/api/language"); } catch { languageInfo = { native: "zh-CN", nativeOptions: {} }; }
  }
  return languageInfo;
}
function storedLang(code) { return !code || code === "zh-TW" ? "zh-CN" : code; }  // Traditional is stored as Simplified
function langName(code) { return languageInfo?.nativeOptions?.[code] || code; }
// The label in front of a translation: 中文 for Chinese, otherwise the language's own name.
function translationName(code) { return storedLang(code) === "zh-CN" ? "中文" : langName(code); }

// Asks before translating a video or article again, saying which engine and language will be used.
async function confirmRetranslate(count, what) {
  let settings, lang;
  try { [settings, lang] = await Promise.all([api("/api/settings"), loadLanguage()]); }
  catch (e) { toast(e.message); return false; }
  const target = langName(lang.native);
  const how = lang.native === "en"
    ? "改为只用英文释义，不翻译字幕。"
    : settings.engine === "api"
      ? `用 ${settings.model} 翻译成${target}，并按单词、短语对照。\n会按服务商价格计费。`
      : `用本地离线翻译翻成${target}（没有短语对照）。第一次用这种语言时会先下载它的离线翻译模型。`;
  return confirmDialog(`重新翻译${what}的 ${count} 句？`, { detail: how, ok: "重新翻译" });
}

// A dialog in the middle of the page (the browser's own confirm/alert sit at the top edge).
// Resolves true for the main button; Esc, the backdrop and Cancel resolve false.
function showDialog(message, { detail = "", ok = "确定", cancel = "取消", danger = false, alert = false } = {}) {
  return new Promise(resolve => {
    const dialog = document.createElement("dialog");
    dialog.className = "app-dialog";
    dialog.innerHTML = `
      <p class="app-dialog-msg"></p>
      ${detail ? `<p class="app-dialog-detail"></p>` : ""}
      <div class="app-dialog-actions">
        ${alert ? "" : `<button type="button" class="btn" data-answer="0">${esc(cancel)}</button>`}
        <button type="button" class="btn primary${danger ? " danger" : ""}" data-answer="1">${esc(ok)}</button>
      </div>`;
    $(".app-dialog-msg", dialog).textContent = message;
    if (detail) $(".app-dialog-detail", dialog).textContent = detail;
    let answer = false;
    dialog.addEventListener("click", e => {
      const b = e.target.closest("[data-answer]");
      if (b) { answer = b.dataset.answer === "1"; dialog.close(); }
      else if (e.target === dialog) dialog.close();  // a click on the backdrop
    });
    dialog.addEventListener("close", () => { dialog.remove(); resolve(answer); });
    document.body.append(dialog);
    dialog.showModal();
    $("[data-answer='1']", dialog).focus();
  });
}
function confirmDialog(message, options = {}) { return showDialog(message, options); }
function alertDialog(message) { return showDialog(message, { alert: true, ok: "知道了" }); }

// A bar saying the content was translated into another language than the learner's, with a button to switch.
function showLanguageNotice(el, contentLang, what, onSwitch) {
  loadLanguage().then(lang => {
    if (storedLang(lang.native) === storedLang(contentLang)) { el.hidden = true; return; }
    // label: value pairs read naturally in every interface language (no language name in mid-sentence)
    el.innerHTML = `<span>译文语言：<b>${esc(langName(storedLang(contentLang)))}</b> · 你的母语：<b>${esc(langName(lang.native))}</b></span>
      <button type="button" class="btn">↻ 重新翻译：${esc(langName(lang.native))}</button>`;
    el.querySelector("button").onclick = onSwitch;
    el.hidden = false;
  });
}

function toast(msg) {
  let el = $(".toast");
  if (!el) { el = document.createElement("div"); el.className = "toast"; document.body.appendChild(el); }
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 1600);
}

// Offline text-to-speech (macOS system voices).
// Read-aloud voices by accent. IELTS recordings are mostly British (also Australian and others); CET recordings
// are mostly American. Among the voices this computer has, natural-sounding ones win: macOS Premium/Enhanced
// voices, Edge's Natural voices, then Chrome's Google voices, then the system's standard ones.
const VOICE_ACCENTS = {
  uk: { lang: "en-GB", names: /Serena|Daniel|Kate|Arthur|Martha|Stephanie|Jamie|Oliver|Google UK|Sonia|Libby|Ryan|Maisie|Thomas/ },
  "uk-male": { lang: "en-GB", names: /Daniel|Arthur|Oliver|Jamie|Google UK English Male|Ryan|Thomas/ },
  us: { lang: "en-US", names: /Ava|Zoe|Allison|Samantha|Evan|Tom|Nathan|Google US|Aria|Jenny|Guy|Michelle|Alex/ },
  au: { lang: "en-AU", names: /Karen|Lee|Matilda|Catherine|Natasha|William|Gordon/ },
};
function pickVoice(accent = readPreference("voice")) {
  const want = VOICE_ACCENTS[accent] || VOICE_ACCENTS.uk;
  const voices = "speechSynthesis" in window ? speechSynthesis.getVoices() : [];
  const score = v => {
    const lang = v.lang.replace("_", "-");
    if (!lang.startsWith("en")) return -1;
    let s = lang === want.lang ? 100 : 0;
    if (/Premium|Enhanced|Neural|Natural/i.test(v.name)) s += 40;
    if (/Google/.test(v.name)) s += 20;
    if (want.names.test(v.name)) s += 10;
    if (/Grandma|Grandpa|Eddy|Flo|Reed|Rocko|Sandy|Shelley|Bad News|Bells|Boing|Bubbles|Cellos|Jester|Organ|Superstar|Trinoids|Whisper|Wobble|Zarvox|Albert|Junior|Ralph|Fred|Kathy/.test(v.name)) s -= 60;
    return s;
  };
  return voices.map(v => [score(v), v]).filter(([s]) => s > 0).sort((a, b) => b[0] - a[0])[0]?.[1] || null;
}
if ("speechSynthesis" in window) speechSynthesis.getVoices();  // voices load asynchronously: start early

// The neural voice (Kokoro, run by the local server) reads British and American English much more naturally than
// system voices. Until its model is downloaded — the first use starts that — the system voice stands in.
const NEURAL_ACCENTS = ["uk", "uk-male", "us"];
const ttsAudio = new Audio();
let ttsState = null, ttsCheckedAt = 0;
async function neuralState() {
  if (ttsState?.status === "ready" || Date.now() - ttsCheckedAt < 10000) return ttsState || { status: "unknown" };
  ttsCheckedAt = Date.now();
  try { ttsState = await api("/api/tts/status"); } catch { ttsState = { status: "error" }; }
  return ttsState;
}
function useNeural() { return readPreference("ttsEngine") === "neural" && NEURAL_ACCENTS.includes(readPreference("voice")); }
function speechUrl(text, rate) {
  return `/api/tts?${new URLSearchParams({ text, accent: readPreference("voice"), speed: String(Math.round(rate * 100) / 100) })}`;
}
// Warm the server's cache for something about to be read (e.g. the next card's sentence).
function prefetchSpeech(text, rate = 1) {
  if (text && useNeural() && ttsState?.status === "ready") fetch(speechUrl(text, rate)).catch(() => {});
}

function speak(text, rate = 0.95) {
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  ttsAudio.pause();
  if (!useNeural()) return systemSpeak(text, rate);
  neuralState().then(state => {
    if (state.status !== "ready") {
      if (state.status === "missing") {
        ttsState = { status: "downloading" };
        api("/api/tts/download", { method: "POST" }).catch(() => {});
        toast("正在下载神经语音（约 165 MB），下载好之前先用系统语音");
      }
      return systemSpeak(text, rate);
    }
    ttsAudio.src = speechUrl(text, rate);
    ttsAudio.play().catch(() => systemSpeak(text, rate));
  });
}

function systemSpeak(text, rate = 0.95) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const voice = pickVoice();
  u.lang = voice ? voice.lang : (VOICE_ACCENTS[readPreference("voice")] || VOICE_ACCENTS.uk).lang;
  if (voice) u.voice = voice;
  u.rate = rate;
  speechSynthesis.speak(u);
}

// ---- Dictation grading: shared by the player and the mistakes notebook.
const DICT_PASS = 0.9; // below this a sentence goes on the "练错句" list
const NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
  "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"];
const CONTRACTIONS = [[/^can't$/, "can not"], [/^cannot$/, "can not"], [/^won't$/, "will not"], [/^shan't$/, "shall not"],
  [/^(\w+)n't$/, "$1 not"], [/^(\w+)'m$/, "$1 am"], [/^(\w+)'re$/, "$1 are"], [/^(\w+)'ve$/, "$1 have"],
  [/^(\w+)'ll$/, "$1 will"], [/^(\w+)'d$/, "$1 would"], [/^(\w+)'s$/, "$1 is"]];

function dictTokens(text) {
  return text.replace(/[’‘`]/g, "'").match(/[A-Za-z0-9]+(?:'[A-Za-z]+)*/g) || [];
}

// British and American spellings compare equal (IELTS accepts both).
function spelling(w) {
  if (w.length <= 4) return w;
  return w.replace(/our(s?)$/, "or$1").replace(/is(e|ed|es|ing|ation|ations)$/, "iz$1")
    .replace(/ys(e|ed|es|ing)$/, "yz$1").replace(/tre(s?)$/, "ter$1");
}

function normalizeWord(word) {
  let w = word.toLowerCase();
  const n = NUM_WORDS.indexOf(w);
  if (n >= 0) return [String(n)];
  if (w === "ok") w = "okay";
  for (const [re, full] of CONTRACTIONS) if (re.test(w)) return w.replace(re, full).split(" ").map(spelling);
  return [spelling(w)];
}

function flatten(words) {
  const flat = [];
  words.forEach((word, owner) => normalizeWord(word).forEach(norm => flat.push({ norm, owner })));
  return flat;
}

function editDistance(a, b) {
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    prev = row;
  }
  return prev[b.length];
}

function lcsPairs(a, b) {
  const n = a.length, m = b.length;
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const pairs = [];
  for (let i = 0, j = 0; i < n && j < m;) {
    if (a[i] === b[j]) { pairs.push([i, j]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) i++;
    else j++;
  }
  return pairs;
}

// Compare what was typed with the cue text, word by word.
function gradeDictation(answer, typed) {
  const words = dictTokens(answer), typedWords = dictTokens(typed);
  const a = flatten(words), b = flatten(typedWords);
  const status = a.map(() => ({ s: "miss", typed: null }));
  const extras = [];
  let pi = -1, pj = -1;
  for (const [ni, nj] of [...lcsPairs(a.map(x => x.norm), b.map(x => x.norm)), [a.length, b.length]]) {
    const gapA = [], gapB = [];
    for (let i = pi + 1; i < ni; i++) gapA.push(i);
    for (let j = pj + 1; j < nj; j++) gapB.push(j);
    gapA.forEach((i, k) => {
      const j = gapB[k];
      if (j === undefined) return;
      const close = editDistance(a[i].norm, b[j].norm) <= Math.max(1, Math.floor(a[i].norm.length / 4));
      status[i] = { s: close ? "spell" : "wrong", typed: typedWords[b[j].owner] };
    });
    gapB.slice(gapA.length).forEach(j => extras.push(typedWords[b[j].owner]));
    if (ni < a.length) status[ni] = { s: "ok", typed: typedWords[b[nj].owner] };
    pi = ni; pj = nj;
  }
  const ok = status.filter(x => x.s === "ok").length, spell = status.filter(x => x.s === "spell").length;
  // rounded like the server stores it, so the result and the saved score show the same percentage
  const score = a.length ? Math.round((ok + spell * 0.5) / (a.length + extras.length * 0.5) * 1000) / 1000 : 1;
  const display = words.map((text, owner) => {
    const parts = status.filter((_, i) => a[i].owner === owner);
    const kinds = new Set(parts.map(p => p.s));
    const s = kinds.size === 1 ? [...kinds][0] : [...kinds].every(k => k === "ok" || k === "spell") ? "spell" : "wrong";
    const typedText = [...new Set(parts.map(p => p.typed).filter(Boolean))].join(" ");
    return { text, s, typed: typedText };
  });
  return { score, words: display, extras: [...new Set(extras)] };
}

// The graded sentence: each word marked ok / spelling / misheard / missed. `hint` goes on the right of the score.
function gradeHtml(result, hint = "") {
  const pct = Math.round(result.score * 100);
  const verdict = pct === 100 ? "全对" : pct >= 90 ? "很好，看看小错" : pct >= 60 ? "对照红色部分，再听一遍" : "建议慢速重听几遍";
  const words = result.words.map(w => w.s === "ok"
    ? `<span class="dw ok">${esc(w.text)}</span>`
    : `<span class="dw ${w.s}">${w.typed && w.s !== "miss" ? `<s>${esc(w.typed)}</s>` : ""}<span>${esc(w.text)}</span></span>`).join(" ");
  return `
    <div class="dict-score ${pct >= DICT_PASS * 100 ? "good" : "bad"}"><b>${pct}%</b><span>${verdict}</span>${hint ? `<span class="dict-next">${hint}</span>` : ""}</div>
    <div class="dict-words">${words}</div>
    ${result.extras.length ? `<div class="dict-extra">多写了：${result.extras.map(esc).join("、")}</div>` : ""}
    <div class="dict-legend"><span class="dw spell"><span>拼写</span></span><span class="dw wrong"><span>听错</span></span><span class="dw miss"><span>漏听</span></span></div>`;
}
