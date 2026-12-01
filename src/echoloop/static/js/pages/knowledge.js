import {
  ensureConnectedSpeechPreferences, fetchConnectedSpeech,
  renderConnectedSpeechLine, drawLinkArcs,
} from "/static/js/shared/connected_speech.js";

let payload = { categories: [], rules: [], aliases: {}, cheatsheets: { weak_forms: [], contractions: [], ipa_symbols: [] }, sandbox_presets: [] };
let ruleIndexMap = new Map();
let tab = "catalog";
let categoryFilter = "", practiceFilter = "";
let currentRuleId = null;
let cheatTab = "weak_forms";
let sandboxData = null, sandboxHitFilter = null;
let audioRun = 0, activeUtterance = null;
let examplesRequest = 0, sandboxRequest = 0;

const TABS = [["catalog", "规则图谱", "catalogPanel"], ["sandbox", "实时拆解器", "sandboxPanel"], ["cheatsheet", "速查手册", "cheatsheetPanel"]];
const CHEAT_TABS = [["weak_forms", "虚词强弱读"], ["contractions", "高频缩读"], ["ipa_symbols", "特殊音标"]];

function resolveRuleId(key) {
  if (ruleIndexMap.has(key)) return key;
  const alias = payload.aliases[key];
  return alias && ruleIndexMap.has(alias) ? alias : null;
}

function syncUrl(replace = false) {
  const url = new URL(location.href);
  url.searchParams.set("tab", tab);
  if (tab === "catalog" && currentRuleId) url.searchParams.set("rule", currentRuleId);
  else url.searchParams.delete("rule");
  const fn = replace ? "replaceState" : "pushState";
  history[fn](history.state, "", url);
}

function renderTabs() {
  $("#knowTabs").innerHTML = TABS.map(([id, label]) =>
    `<button type="button" class="btn${id === tab ? " on" : ""}" role="tab" aria-selected="${id === tab}" data-know-tab="${id}">${label}</button>`).join("");
  for (const [id, , panelId] of TABS) $(`#${panelId}`).hidden = id !== tab;
}

function stopAudio() {
  audioRun++;
  ttsAudio.onended = null;
  ttsAudio.onerror = null;
  ttsAudio.pause();
  if (activeUtterance) activeUtterance.onend = activeUtterance.onerror = null;
  activeUtterance = null;
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  document.querySelectorAll(".example-row.is-speaking, .cheat-ex.is-speaking").forEach(row => row.classList.remove("is-speaking"));
}

function playDemoText(text, rate, row = null) {
  stopAudio();
  const run = audioRun;
  row?.classList.add("is-speaking");
  const finish = () => {
    if (run !== audioRun) return;
    audioRun++;
    ttsAudio.onended = ttsAudio.onerror = null;
    activeUtterance = null;
    row?.classList.remove("is-speaking");
  };
  let fellBack = false;
  const systemFallback = () => {
    if (run !== audioRun || fellBack) return;
    fellBack = true;
    ttsAudio.onended = ttsAudio.onerror = null;
    ttsAudio.pause();
    if (!("speechSynthesis" in window)) return finish();
    try {
      const utterance = new SpeechSynthesisUtterance(text);
      const voice = pickVoice();
      utterance.lang = voice ? voice.lang : (VOICE_ACCENTS[readPreference("voice")] || VOICE_ACCENTS.uk).lang;
      if (voice) utterance.voice = voice;
      utterance.rate = rate;
      utterance.onend = utterance.onerror = finish;
      activeUtterance = utterance;
      speechSynthesis.speak(utterance);
    } catch { finish(); }
  };
  if (!useNeural()) return systemFallback();
  neuralState().then(state => {
    if (run !== audioRun) return;
    if (state?.status !== "ready") {
      if (state?.status === "missing") {
        ttsState = { status: "downloading" };
        api("/api/tts/download", { method: "POST" }).catch(() => {});
        toast("正在下载神经语音（约 165 MB），下载好之前先用系统语音");
      }
      return systemFallback();
    }
    ttsAudio.onended = finish;
    ttsAudio.onerror = systemFallback;
    ttsAudio.src = speechUrl(text, rate);
    try { ttsAudio.play().catch(systemFallback); } catch { systemFallback(); }
  }).catch(systemFallback);
}

// ---------- Rule catalog ----------
function renderCategoryFilter() {
  const chips = [["", "全部"], ...payload.categories.map(c => [c.id, c.title_zh])];
  $("#categoryFilter").innerHTML = chips.map(([id, label]) =>
    `<button type="button" class="btn${id === categoryFilter ? " on" : ""}" data-cat-filter="${id}">${esc(label)}</button>`).join("");
}
function renderPracticeFilter() {
  const chips = [["", "全部"], ["produce", "建议模仿"], ["understand", "只需听懂"]];
  $("#practiceFilter").innerHTML = chips.map(([id, label]) =>
    `<button type="button" class="btn${id === practiceFilter ? " on" : ""}" data-practice-filter="${id}">${esc(label)}</button>`).join("");
}
function filteredRules() {
  return payload.rules.filter(r =>
    (!categoryFilter || r.category === categoryFilter) &&
    (!practiceFilter || r.practice === practiceFilter));
}
function renderRuleGrid() {
  const rules = filteredRules();
  $("#ruleCount").textContent = `共 ${rules.length} 条规则`;
  $("#ruleGrid").innerHTML = rules.map(r => {
    const cat = payload.categories.find(c => c.id === r.category);
    return `<button type="button" class="rule-card" data-rule-id="${esc(r.id)}">
      <div class="rule-card-top">
        <span class="rule-card-cat">${esc(cat ? cat.title_zh : r.category)}</span>
        <span class="strategy-badge ${r.practice}">${r.practice === "produce" ? "建议模仿" : "只需听懂"}</span>
      </div>
      <div class="rule-card-title">${esc(r.title_zh)} <span class="rule-card-title-en">${esc(r.title_en)}</span></div>
      <div class="rule-card-summary">${esc(r.summary_zh)}</div>
      <div class="rule-card-preview">${esc(r.preview_text)} · [${esc(r.preview_ipa)}]</div>
    </button>`;
  }).join("");
}

function ruleDetailShell(rule) {
  const cat = payload.categories.find(c => c.id === rule.category);
  let display = "learner";
  try { display = localStorage.getItem("csDisplay") || "learner"; } catch {}
  return `
    <div class="rule-detail-head">
      <div class="rule-detail-tags">
        <span class="rule-card-cat">${esc(cat ? cat.title_zh : rule.category)}</span>
        <span class="strategy-badge ${rule.practice}">${rule.practice === "produce" ? "建议模仿" : "只需听懂"}</span>
        <span class="muted">${esc(rule.register)}</span>
      </div>
      <div class="rule-detail-title">${esc(rule.title_zh)} <span class="rule-detail-title-en">${esc(rule.title_en)}</span></div>
      <p class="rule-detail-summary">${esc(rule.summary_zh)}</p>
    </div>
    <div class="rule-block"><h3>学习策略</h3><p>${esc(rule.strategy_zh)}</p></div>
    <div class="rule-block">
      <h3>触发条件与避坑边界</h3>
      <div class="rule-trigger-exception">
        <div><strong class="ok">✓ 会发生</strong><ul>${rule.triggers.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>
        <div><strong class="no">✗ 避坑例外</strong><ul>${rule.exceptions.length ? rule.exceptions.map(t => `<li>${esc(t)}</li>`).join("") : "<li>暂无特殊例外</li>"}</ul></div>
      </div>
    </div>
    <div class="rule-block"><h3>发音动作</h3><p>${esc(rule.articulation_zh)}</p></div>
    <div class="rule-block"><h3>听辨技巧</h3><p>${esc(rule.listening_zh)}</p></div>
    <div class="rule-block">
      <h3>互动例句示范</h3>
      <div class="example-controls">
        <span class="select-wrap"><select class="btn" id="exDisplay"><option value="learner"${display === "ipa" ? "" : " selected"}>教学易读</option><option value="ipa"${display === "ipa" ? " selected" : ""}>严格 IPA</option></select></span>
        <span class="select-wrap"><select class="btn" id="exStyle"><option value="careful"${rule.demo_style === "careful" ? " selected" : ""}>慢速原形</option><option value="natural"${rule.demo_style === "natural" ? " selected" : ""}>自然语流</option><option value="casual"${rule.demo_style === "casual" ? " selected" : ""}>快速口语</option></select></span>
      </div>
      <div id="exampleBody"></div>
    </div>
    <div class="rule-jump"><button type="button" class="btn primary" id="jumpToSandbox">在实时拆解器中测试我的例句 →</button></div>`;
}

async function renderExamples(rule) {
  const display = $("#exDisplay") ? $("#exDisplay").value : "learner";
  const style = $("#exStyle") ? $("#exStyle").value : rule.demo_style;
  const body = $("#exampleBody");
  const request = ++examplesRequest;
  const isCurrent = () => request === examplesRequest && tab === "catalog" && currentRuleId === rule.id && body.isConnected;
  stopAudio();
  body.textContent = "加载中…";
  try {
    const sentences = rule.examples.map(e => e.text);
    const accent = rule.accent_note === "all" ? $("#knowAccent").value : rule.demo_accent;
    const results = await fetchConnectedSpeech(sentences, { accent, style, display_mode: display });
    if (!isCurrent()) return;
    body.innerHTML = rule.examples.map((ex, i) => `
      <div class="example-row" data-example-idx="${i}">
        <div class="cs-line-host"></div>
        <div class="example-row-zh">${esc(ex.zh)}</div>
        <div class="example-row-note">${esc(ex.note)}</div>
        <div class="example-row-actions">
          <button type="button" class="btn" data-play="${i}" data-rate="0.75">慢 0.75x</button>
          <button type="button" class="btn" data-play="${i}" data-rate="1.0">常 1.0x</button>
        </div>
      </div>`).join("");
    results.forEach((csData, i) => {
      const host = body.querySelector(`[data-example-idx="${i}"] .cs-line-host`);
      if (host && csData) {
        const line = renderConnectedSpeechLine(csData, {}, {});
        host.append(line);
        drawLinkArcs(line, csData.links || []);
      }
    });
    body.querySelectorAll("[data-play]").forEach(btn => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.play);
        const rate = Number(btn.dataset.rate);
        const row = body.querySelector(`[data-example-idx="${idx}"]`);
        playDemoText(rule.examples[idx].text, rate, row);
      });
    });
  } catch {
    if (isCurrent()) body.textContent = "加载例句失败，请重试。";
  }
}

function openRuleDetail(ruleId, push = true) {
  const resolved = resolveRuleId(ruleId);
  if (!resolved) return;
  sandboxRequest++;
  stopAudio();
  currentRuleId = resolved;
  const rule = ruleIndexMap.get(resolved);
  $("#ruleCatalog").hidden = true;
  $("#ruleDetail").hidden = false;
  $("#ruleDetailBody").innerHTML = ruleDetailShell(rule);
  renderExamples(rule);
  $("#exDisplay").addEventListener("change", () => renderExamples(rule));
  $("#exStyle").addEventListener("change", () => renderExamples(rule));
  $("#jumpToSandbox").addEventListener("click", () => {
    const text = rule.examples[0]?.text || "";
    examplesRequest++;
    stopAudio();
    tab = "sandbox";
    renderTabs();
    renderSandboxPresets();
    $("#sandboxInput").value = text;
    runSandbox();
    syncUrl();
  });
  if (push) syncUrl();
}

function backToCatalog(push = true) {
  examplesRequest++;
  stopAudio();
  currentRuleId = null;
  $("#ruleDetail").hidden = true;
  $("#ruleCatalog").hidden = false;
  renderCategoryFilter(); renderPracticeFilter(); renderRuleGrid();
  if (push) syncUrl();
}

function stepRule(delta) {
  let rules = filteredRules();
  if (!rules.some(rule => rule.id === currentRuleId)) rules = payload.rules;
  const idx = rules.findIndex(r => r.id === currentRuleId);
  if (idx === -1) return;
  const next = rules[(idx + delta + rules.length) % rules.length];
  openRuleDetail(next.id);
}

// ---------- Sandbox ----------
function renderSandboxPresets() {
  $("#sandboxPresets").innerHTML = payload.sandbox_presets.map(p =>
    `<button type="button" class="btn" data-preset="${esc(p)}">${esc(p)}</button>`).join("");
}

function hasSpecificLinks(csData) {
  return (csData.links || []).some(link =>
    ["cv_linking", "linking_r", "shared_consonant", "glide_j", "glide_w"].includes(link.type));
}

function collectHitRules(csData) {
  const ids = new Set();
  const specificLink = hasSpecificLinks(csData);
  for (const token of csData.tokens || []) for (const key of token.phenomena || []) {
    const r = resolveRuleId(key);
    if (r && !(specificLink && key === "linking")) ids.add(r);
  }
  for (const link of csData.links || []) {
    const r = resolveRuleId(link.type);
    if (r && !(specificLink && link.type === "linking")) ids.add(r);
  }
  return [...ids];
}

function renderSandboxHits(csData) {
  const hitIds = collectHitRules(csData);
  $("#sandboxHits").innerHTML = hitIds.map(id => {
    const rule = ruleIndexMap.get(id);
    return `<button type="button" class="btn${sandboxHitFilter === id ? " on" : ""}" data-hit="${esc(id)}">${esc(rule.title_zh)}</button>`;
  }).join("") || '<span class="muted">未检测到特别的音变现象。</span>';
  updateHitDetail();
}

function updateHitDetail() {
  const stage = $("#sandboxStage");
  stage.querySelectorAll(".cs-token").forEach(t => t.classList.remove("is-highlighted"));
  const box = $("#sandboxHitDetail");
  if (!sandboxHitFilter || !sandboxData) { box.hidden = true; return; }
  const rule = ruleIndexMap.get(sandboxHitFilter);
  if (!rule) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = `<div class="rule-block"><h3>${esc(rule.title_zh)}</h3><p>${esc(rule.summary_zh)}</p>
    <button type="button" class="btn" id="hitJumpRule">查看规则详解 →</button></div>`;
  $("#hitJumpRule").addEventListener("click", () => {
    tab = "catalog";
    renderTabs();
    $("#ruleCatalog").hidden = true; $("#ruleDetail").hidden = false;
    openRuleDetail(sandboxHitFilter);
  });
  const specificLink = hasSpecificLinks(sandboxData);
  (sandboxData.tokens || []).forEach(token => {
    const prefix = `p${token.idx}-`;
    const matches = (token.phenomena || []).some(k => !(specificLink && k === "linking") && resolveRuleId(k) === sandboxHitFilter)
      || (sandboxData.links || []).some(link => !(specificLink && link.type === "linking") && resolveRuleId(link.type) === sandboxHitFilter
        && [link.from_phone_id, link.to_phone_id].some(id => id?.startsWith(prefix)));
    if (matches) stage.querySelector(`.cs-token[data-cs-token="${token.idx}"]`)?.classList.add("is-highlighted");
  });
}

async function runSandbox() {
  const request = ++sandboxRequest;
  stopAudio();
  sandboxData = null;
  sandboxHitFilter = null;
  $("#sandboxHits").innerHTML = "";
  $("#sandboxHitDetail").hidden = true;
  const text = $("#sandboxInput").value.trim();
  if (!text) { $("#sandboxStage").textContent = ""; return; }
  const accent = $("#sandboxAccent").value;
  const style = $("#sandboxStyle").value;
  const display = $("#sandboxDisplay").value;
  const stage = $("#sandboxStage");
  stage.textContent = "拆解中…";
  try {
    const [csData] = await fetchConnectedSpeech([text], { accent, style, display_mode: display });
    if (request !== sandboxRequest || tab !== "sandbox") return;
    sandboxData = csData;
    sandboxHitFilter = null;
    stage.innerHTML = "";
    const line = renderConnectedSpeechLine(csData, {}, {});
    stage.append(line);
    drawLinkArcs(line, csData.links || []);
    renderSandboxHits(csData);
  } catch {
    if (request === sandboxRequest && tab === "sandbox") stage.textContent = "拆解失败，请检查输入后重试。";
  }
}

// ---------- Cheatsheet ----------
const PLAY_ICON = `<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2.5 1.2a.6.6 0 0 1 .92-.5l6.6 4.8a.6.6 0 0 1 0 .98l-6.6 4.8a.6.6 0 0 1-.92-.5Z" fill="currentColor"/></svg>`;

function renderCheatTabs() {
  $("#cheatTabs").innerHTML = CHEAT_TABS.map(([id, label]) =>
    `<button type="button" class="btn${id === cheatTab ? " on" : ""}" role="tab" data-cheat-tab="${id}">${label}</button>`).join("");
}

function matchesSearch(hay, q) { return hay.toLowerCase().includes(q); }

function posDataAttr(posZh) {
  posZh = posZh || "";
  if (/介词|不定式/.test(posZh)) return "prep";
  if (/连词/.test(posZh)) return "conj";
  if (/代词/.test(posZh)) return "pron";
  if (/情态动词|助动词|be\s*动词/.test(posZh)) return "v";
  if (/副词/.test(posZh)) return "adv";
  return "other";
}

function highlightTargetWord(sentence, targetWord, variant) {
  sentence = sentence || "";
  const primary = (targetWord || "").split(/[\/·,]/)[0]?.trim() || targetWord || "";
  if (!primary) return esc(sentence);
  const safe = primary.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`\\b${safe}('\\w+)?\\b`, "gi");
  const matches = [];
  let m;
  while ((m = re.exec(sentence))) matches.push({ index: m.index, length: m[0].length, text: m[0] });
  if (!matches.length) return esc(sentence);
  let chosen;
  if (variant === "strong") {
    chosen = matches.find(x => x.text === x.text.toUpperCase() && /[A-Z]/.test(x.text)) || matches[matches.length - 1];
  } else {
    chosen = matches[0];
  }
  const cls = variant === "weak" ? "cheat-hl-weak" : variant === "accent" ? "cheat-hl-accent" : "cheat-hl-strong";
  const tag = variant === "weak" ? "span" : "mark";
  return esc(sentence.slice(0, chosen.index))
    + `<${tag} class="${cls}">${esc(chosen.text)}</${tag}>`
    + esc(sentence.slice(chosen.index + chosen.length));
}

function cheatEmptyState(q) {
  return `<div class="cheat-empty">没有找到匹配${q ? `“${esc(q)}”` : ""}的条目，试试其他关键词</div>`;
}

function renderWeakForms(q) {
  const headers = ["词条", "弱读", "强读", "弱读例句", "强读例句"];
  const rows = payload.cheatsheets.weak_forms.filter(w =>
    !q || matchesSearch([w.word, w.pos_zh, w.weak_example, w.weak_example_zh, w.strong_example, w.strong_example_zh].join(" "), q));
  if (!rows.length) return cheatEmptyState(q);
  return `<table class="cheat-table"><thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${
    rows.map(w => {
      const weakIpa = esc(w.weak_ipa || "").replace(/\s*\/\s*/g, " · ");
      return `<tr>
        <td data-label="词条"><strong class="cheat-word">${esc(w.word)}</strong><span class="pos-tag" data-pos="${posDataAttr(w.pos_zh)}">${esc(w.pos_zh)}</span></td>
        <td data-label="弱读"><span class="ipa-pill weak">/${weakIpa}/</span></td>
        <td data-label="强读"><span class="ipa-pill strong">/${esc(w.strong_ipa)}/</span></td>
        <td data-label="弱读例句"><div class="cheat-ex">
          <div><span class="cheat-ex-en">${highlightTargetWord(w.weak_example, w.word, "weak")}</span><div class="muted cheat-ex-zh">${esc(w.weak_example_zh)}</div></div>
          <button type="button" class="cheat-play" data-speak="${esc(w.weak_example)}" aria-label="朗读弱读例句：${esc(w.weak_example)}" title="朗读弱读例句">${PLAY_ICON}</button>
        </div></td>
        <td data-label="强读例句"><div class="cheat-ex">
          <div><span class="cheat-ex-en">${highlightTargetWord(w.strong_example, w.word, "strong")}</span><div class="muted cheat-ex-zh">${esc(w.strong_example_zh)}</div></div>
          <button type="button" class="cheat-play" data-speak="${esc(w.strong_example)}" aria-label="朗读强读例句：${esc(w.strong_example)}" title="朗读强读例句">${PLAY_ICON}</button>
        </div></td>
      </tr>`;
    }).join("")
  }</tbody></table>`;
}

function renderContractions(q) {
  const headers = ["完整 → 缩读", "音标", "例句", "禁用场景"];
  const rows = payload.cheatsheets.contractions.filter(c =>
    !q || matchesSearch([c.full, c.reduced, c.example, c.example_zh, c.blocker].join(" "), q));
  if (!rows.length) return cheatEmptyState(q);
  return `<table class="cheat-table"><thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${
    rows.map(c => `<tr>
      <td data-label="完整 → 缩读"><div class="cheat-full">${esc(c.full)}</div><div class="cheat-reduced">→ ${esc(c.reduced)}</div></td>
      <td data-label="音标"><span class="ipa-pill accent">/${esc(c.ipa)}/</span></td>
      <td data-label="例句"><div class="cheat-ex">
        <div><span class="cheat-ex-en">${highlightTargetWord(c.example, c.reduced, "accent")}</span><div class="muted cheat-ex-zh">${esc(c.example_zh)}</div></div>
        <button type="button" class="cheat-play" data-speak="${esc(c.example)}" aria-label="朗读例句：${esc(c.example)}" title="朗读">${PLAY_ICON}</button>
      </div></td>
      <td data-label="禁用场景"><div class="cheat-blocker-box">⚠ ${esc(c.blocker)}</div></td>
    </tr>`).join("")
  }</tbody></table>`;
}

function renderIpaSymbols(q) {
  const headers = ["音标", "名称与听辨", "例词示范", "所属规则"];
  const rows = payload.cheatsheets.ipa_symbols.filter(s =>
    !q || matchesSearch([s.symbol, s.name_zh, s.learner, s.example_word, s.cue_zh].join(" "), q));
  if (!rows.length) return cheatEmptyState(q);
  return `<table class="cheat-table"><thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${
    rows.map(s => {
      const ruleTitle = ruleIndexMap.get(resolveRuleId(s.rule_id))?.title_zh || s.rule_id;
      return `<tr>
        <td data-label="音标"><span class="ipa-symbol-badge">${esc(s.symbol)}</span></td>
        <td data-label="名称与听辨"><div><strong>${esc(s.name_zh)}</strong>${s.learner ? `<span class="muted" style="margin-inline-start:6px;font-size:11.5px;">${esc(s.learner)}</span>` : ""}</div><div class="muted cheat-ex-zh">${esc(s.cue_zh)}</div></td>
        <td data-label="例词示范"><div class="cheat-ex">
          <div><span class="cheat-ex-en" style="font-family:var(--serif);font-size:15.5px;font-weight:600;">${esc(s.example_word)}</span> <span class="ipa-pill weak">[${esc(s.example_ipa)}]</span></div>
          <button type="button" class="cheat-play" data-speak="${esc(s.example_word)}" aria-label="朗读例词：${esc(s.example_word)}" title="朗读">${PLAY_ICON}</button>
        </div></td>
        <td data-label="所属规则"><button type="button" class="cheat-rule-link" data-goto-rule="${esc(s.rule_id)}">${esc(ruleTitle)} →</button></td>
      </tr>`;
    }).join("")
  }</tbody></table>`;
}

function renderCheatBody() {
  const q = $("#cheatSearch").value.trim().toLowerCase();
  const body = $("#cheatBody");
  const total = payload.cheatsheets[cheatTab]?.length || 0;
  let html;
  if (cheatTab === "weak_forms") html = renderWeakForms(q);
  else if (cheatTab === "contractions") html = renderContractions(q);
  else html = renderIpaSymbols(q);
  body.innerHTML = html;
  const shown = body.querySelectorAll("tbody tr").length;
  const countEl = $("#cheatCount");
  if (countEl) countEl.textContent = q ? `匹配 ${shown} / ${total} 项` : `共 ${total} 项`;
}

// ---------- Init / URL state ----------
function applyUrlState() {
  examplesRequest++;
  sandboxRequest++;
  stopAudio();
  currentRuleId = null;
  $("#ruleCatalog").hidden = false;
  $("#ruleDetail").hidden = true;
  const params = new URL(location.href).searchParams;
  const urlTab = params.get("tab");
  const rule = params.get("rule");
  const text = params.get("text");
  if (rule && resolveRuleId(rule)) {
    tab = "catalog";
    renderTabs();
    renderCategoryFilter(); renderPracticeFilter(); renderRuleGrid();
    openRuleDetail(rule, false);
    return;
  }
  if (urlTab === "sandbox") {
    tab = "sandbox";
    renderTabs();
    renderSandboxPresets();
    if (text) $("#sandboxInput").value = text;
    else if (!$("#sandboxInput").value) $("#sandboxInput").value = payload.sandbox_presets[0] || "";
    runSandbox();
    return;
  }
  if (urlTab === "cheatsheet") {
    tab = "cheatsheet";
    renderTabs();
    renderCheatTabs(); renderCheatBody();
    return;
  }
  tab = "catalog";
  renderTabs();
  renderCategoryFilter(); renderPracticeFilter(); renderRuleGrid();
}

function wireEvents() {
  $("#knowTabs").addEventListener("click", e => {
    const btn = e.target.closest("[data-know-tab]");
    if (!btn) return;
    examplesRequest++;
    sandboxRequest++;
    stopAudio();
    tab = btn.dataset.knowTab;
    renderTabs();
    if (tab === "catalog") backToCatalog(false);
    if (tab === "sandbox") {
      renderSandboxPresets();
      if (!$("#sandboxInput").value) $("#sandboxInput").value = payload.sandbox_presets[0] || "";
      runSandbox();
    }
    if (tab === "cheatsheet") { renderCheatTabs(); renderCheatBody(); }
    syncUrl();
  });

  $("#categoryFilter").addEventListener("click", e => {
    const btn = e.target.closest("[data-cat-filter]");
    if (!btn) return;
    categoryFilter = btn.dataset.catFilter;
    renderCategoryFilter(); renderRuleGrid();
  });
  $("#practiceFilter").addEventListener("click", e => {
    const btn = e.target.closest("[data-practice-filter]");
    if (!btn) return;
    practiceFilter = btn.dataset.practiceFilter;
    renderPracticeFilter(); renderRuleGrid();
  });
  $("#ruleGrid").addEventListener("click", e => {
    const btn = e.target.closest("[data-rule-id]");
    if (btn) openRuleDetail(btn.dataset.ruleId);
  });
  $("#backToCatalog").addEventListener("click", () => backToCatalog());
  $("#prevRule").addEventListener("click", () => stepRule(-1));
  $("#nextRule").addEventListener("click", () => stepRule(1));

  $("#sandboxPresets").addEventListener("click", e => {
    const btn = e.target.closest("[data-preset]");
    if (!btn) return;
    $("#sandboxInput").value = btn.dataset.preset;
    runSandbox();
  });
  $("#sandboxGo").addEventListener("click", runSandbox);
  ["#sandboxAccent", "#sandboxStyle", "#sandboxDisplay"].forEach(selector => $(selector).addEventListener("change", runSandbox));
  $("#sandboxInput").addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); runSandbox(); }
  });
  $("#sandboxSlow").addEventListener("click", () => sandboxData && playDemoText($("#sandboxInput").value.trim(), 0.75));
  $("#sandboxNormal").addEventListener("click", () => sandboxData && playDemoText($("#sandboxInput").value.trim(), 1.0));
  $("#sandboxHits").addEventListener("click", e => {
    const btn = e.target.closest("[data-hit]");
    if (!btn) return;
    sandboxHitFilter = sandboxHitFilter === btn.dataset.hit ? null : btn.dataset.hit;
    renderSandboxHits(sandboxData);
  });

  $("#cheatTabs").addEventListener("click", e => {
    const btn = e.target.closest("[data-cheat-tab]");
    if (!btn) return;
    cheatTab = btn.dataset.cheatTab;
    renderCheatTabs(); renderCheatBody();
  });
  $("#cheatSearch").addEventListener("input", renderCheatBody);
  $("#cheatBody").addEventListener("click", e => {
    const play = e.target.closest("[data-speak]");
    if (play) {
      const exRow = play.closest(".cheat-ex");
      playDemoText(play.dataset.speak, 1.0, exRow || play);
      return;
    }
    const goto = e.target.closest("[data-goto-rule]");
    if (goto) {
      tab = "catalog";
      renderTabs();
      openRuleDetail(goto.dataset.gotoRule);
    }
  });

  $("#knowAccent").addEventListener("change", () => {
    const accent = $("#knowAccent").value;
    try { localStorage.setItem("csAccent", accent); } catch {}
    $("#sandboxAccent").value = accent;
    if (tab === "sandbox") runSandbox();
    else if (tab === "catalog" && currentRuleId) renderExamples(ruleIndexMap.get(currentRuleId));
  });

  window.addEventListener("popstate", applyUrlState);
  window.addEventListener("pagehide", stopAudio);
}

(async function init() {
  await ensureConnectedSpeechPreferences();
  try { payload = await api("/api/connected-speech/knowledge"); } catch { payload = { categories: [], rules: [], aliases: {}, cheatsheets: { weak_forms: [], contractions: [], ipa_symbols: [] }, sandbox_presets: [] }; }
  ruleIndexMap = new Map(payload.rules.map(r => [r.id, r]));
  for (const [selector, key, fallback] of [
    ["#knowAccent", "csAccent", "en-US"], ["#sandboxAccent", "csAccent", "en-US"],
    ["#sandboxStyle", "csStyle", "natural"], ["#sandboxDisplay", "csDisplay", "learner"],
  ]) {
    let value = fallback;
    try { value = localStorage.getItem(key) || fallback; } catch {}
    $(selector).value = value;
    if (!$(selector).value) $(selector).value = fallback;
  }
  wireEvents();
  applyUrlState();
  syncUrl(true);
})();
