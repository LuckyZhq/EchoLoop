import { waitForJob } from "/static/js/shared/jobs.js";

// One page per group: /settings/<group>. Links from before the groups (#translation, #backup …, and the
// even older #agent) go to the group that holds that section.
const settingsLinks = $$(".settings-index a");
const groups = $$(".settings-group");
let groupId = location.pathname.replace(/\/+$/, "").split("/")[2] || "";
const anchor = location.hash.slice(1) === "agent" ? "translation" : location.hash.slice(1);
if (!groups.some(g => g.id === groupId)) {
  const holder = anchor && document.getElementById(anchor)?.closest(".settings-group");
  groupId = holder ? holder.id : groups[0].id;
}
const group = groups.find(g => g.id === groupId);
group.hidden = false;
const activeLink = settingsLinks.find(link => link.pathname === "/settings/" + groupId);
activeLink.setAttribute("aria-current", "page");
document.title = activeLink.querySelector("b").textContent + " · 设置";
const wanted = "/settings/" + groupId + (anchor && anchor !== groupId ? "#" + anchor : "");
if (location.pathname + location.hash !== wanted) history.replaceState(history.state, "", wanted + location.search);
// a section further down the group: land on it once the sections have filled in from the server
if (anchor && anchor !== groupId && document.getElementById(anchor)) {
  const go = () => document.getElementById(anchor).scrollIntoView({ block: "start" });
  requestAnimationFrame(go);
  addEventListener("load", () => setTimeout(go, 300), { once: true });
}

const preferenceControls = $$("[data-preference]");
function showPreference(control) {
  const value = readPreference(control.dataset.preference);
  if (control.type === "checkbox") control.checked = value;
  else control.value = value;
  if (control.dataset.preference === "textSize") {
    const percent = Math.round(Number(value) * 100) + "%";
    control.setAttribute("aria-valuetext", percent);
    $("#textSizeValue").textContent = percent;
    $("#textSizeValue").classList.toggle("is-default", value === "1");
  }
  if (control.dataset.preference === "quality") {
    $("#qualityHint").hidden = !["1440", "2160", "best"].includes(value);
  }
}

const APPEARANCE_PREFS = new Set(["appearance", "textSize", "nowColor", "colorScheme", "readingFont", "eyeCarePalette"]);
const swatchGroups = $$("[data-swatch-preference]");

function showSwatchGroup(groupEl) {
  const value = readPreference(groupEl.dataset.swatchPreference);
  for (const btn of $$(".swatch-btn", groupEl)) {
    btn.setAttribute("aria-pressed", btn.dataset.value === value ? "true" : "false");
  }
}

for (const groupEl of swatchGroups) {
  const name = groupEl.dataset.swatchPreference;
  showSwatchGroup(groupEl);
  groupEl.addEventListener("click", event => {
    const btn = event.target.closest(".swatch-btn");
    if (!btn) return;
    try {
      localStorage.setItem(name, btn.dataset.value);
      applyAppearance();
      toast("偏好已保存");
    } catch {
      toast("无法保存偏好");
    }
    showSwatchGroup(groupEl);
  });
}

for (const control of preferenceControls) {
  const name = control.dataset.preference;
  const options = preferenceOptions[name];
  if (options) control.replaceChildren(...options.map(([value, label]) => new Option(label, value)));
  showPreference(control);
  if (control.type === "range") {
    // Live update while dragging; the "change" handler below saves and confirms on release.
    control.addEventListener("input", () => {
      try { localStorage.setItem(name, control.value); } catch {}
      applyAppearance();
      showPreference(control);
    });
  }
  control.addEventListener("change", () => {
    const value = control.type === "checkbox" ? (control.checked ? "1" : "0") : control.value;
    try {
      localStorage.setItem(name, value);
      if (APPEARANCE_PREFS.has(name)) applyAppearance();
      toast("偏好已保存");
    } catch {
      toast("无法保存偏好");
    }
    showPreference(control);
    if (["csAccent", "csStyle", "csDisplay"].includes(name)) {
      const body = { csAccent: readPreference("csAccent"), csStyle: readPreference("csStyle"), csDisplay: readPreference("csDisplay") };
      api("/api/settings", { method: "POST", body }).catch(() => toast("语流音变偏好未能同步到服务端"));
    }
  });
}
api("/api/settings").then(saved => {
  const pairs = [["csAccent", "csAccent"], ["csStyle", "csStyle"], ["csDisplay", "csDisplay"]];
  for (const [name, key] of pairs) {
    try {
      if (localStorage.getItem(name) === null && preferenceOptions[name].some(([value]) => value === saved[key])) {
        localStorage.setItem(name, saved[key]);
        const control = preferenceControls.find(item => item.dataset.preference === name);
        if (control) showPreference(control);
      }
    } catch {}
  }
}).catch(() => {});
function syncAppearanceControls() {
  preferenceControls.forEach(showPreference);
  swatchGroups.forEach(showSwatchGroup);
}
window.addEventListener("pageshow", syncAppearanceControls);
window.addEventListener("storage", event => {
  for (const control of preferenceControls) {
    if (event.key === null || event.key === control.dataset.preference) showPreference(control);
  }
  for (const groupEl of swatchGroups) {
    if (event.key === null || event.key === groupEl.dataset.swatchPreference) showSwatchGroup(groupEl);
  }
});

// 朗读口音: say which voice will be used, and let it be heard.
if ($("#voiceTry")) {
  const NEURAL_NAMES = { uk: "Kokoro · Emma（英式女声）", "uk-male": "Kokoro · George（英式男声）", us: "Kokoro · Heart（美式女声）" };
  let timer = null;
  const showEngine = async () => {
    clearTimeout(timer);
    let s;
    try { s = await api("/api/tts/status"); } catch { return; }
    ttsState = s;
    const neural = readPreference("ttsEngine") === "neural";
    $("#ttsDownload").hidden = !neural || !(s.status === "missing" || s.status === "error");
    $("#ttsState").textContent = !neural ? "用电脑自带的语音朗读"
      : s.status === "ready" ? "神经语音已就绪：在本机生成，听起来接近真人录音"
      : s.status === "downloading" ? `正在下载神经语音模型… ${s.percent}%`
      : s.status === "error" ? `下载失败：${s.error}`
      : "神经语音在本机生成，听起来接近真人录音；第一次使用时下载模型（约 165 MB）";
    if (s.status === "downloading") timer = setTimeout(showEngine, 1500);
    else if (s.status === "ready") showVoice();
  };
  $("#ttsDownload").onclick = async () => { await api("/api/tts/download", { method: "POST" }); showEngine(); };
  $("#ttsEngine").addEventListener("change", () => { showEngine(); showVoice(); });
  showEngine();
  const showVoice = () => {
    if (useNeural() && ttsState?.status === "ready") {
      $("#voiceName").textContent = `使用：${NEURAL_NAMES[readPreference("voice")]}`;
      return;
    }
    const v = pickVoice();
    const natural = v && /Premium|Enhanced|Neural|Natural|Google/i.test(v.name);
    $("#voiceName").textContent = v
      ? `使用：${v.name}${natural ? "" : "。想要更自然的声音，可以在系统的语音设置里下载「增强」「高级」版本的英文语音，这里会自动选用。"}`
      : "这台电脑没有这种口音的语音，会用默认的英文语音。";
  };
  $("#voiceTry").onclick = () => speak("Some planners propose a compromise: rooftop gardens that grow fresh food for local residents.", 1);
  $("#voiceAccent").addEventListener("change", showVoice);
  if ("speechSynthesis" in window) speechSynthesis.addEventListener("voiceschanged", showVoice);
  showVoice();
}

const textSizeReset = $("#textSizeValue");
if (textSizeReset) textSizeReset.onclick = () => {
  const slider = $("#textSize");
  slider.value = "1";
  slider.dispatchEvent(new Event("change"));
};

// ---------- 存储: sizes and shrinking
function fmtBytes(n) {
  return n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`;
}
// ---------- 外观与语言: one 母语, and the interface language follows it unless asked otherwise
if ($("#nativeLang")) {
  let lang = null;
  const follows = l => l.ui === l.native || !(l.native in l.uiOptions) && l.ui === "en";
  api("/api/language").then(l => {
    lang = l;
    $("#uiLang").replaceChildren(...Object.entries(l.uiOptions).map(([v, label]) => new Option(label, v)));
    $("#nativeLang").replaceChildren(...Object.entries(l.nativeOptions).map(([v, label]) => new Option(label, v)));
    $("#uiLang").value = l.ui;
    $("#nativeLang").value = l.native;
    $("#uiSeparate").checked = !follows(l);
    $("#uiLangRow").hidden = follows(l);
  }).catch(() => {});
  try {
    if (sessionStorage.getItem("nativeChanged")) {
      sessionStorage.removeItem("nativeChanged");
      $("#langStatus").textContent = "已有视频和文章的译文仍是旧语言，在播放器或文章里点「↻ 重新翻译」可逐个重译。";
    }
  } catch { /* private mode */ }
  const switchLanguage = async (changes, note) => {
    try {
      await api("/api/language", { method: "POST", body: changes });
      if (note) try { sessionStorage.setItem("nativeChanged", "1"); } catch { /* private mode */ }
      location.reload();  // the page itself is served in the new language
    } catch (error) { toast(error.message); }
  };
  const chinese = code => code === "zh-CN" || code === "zh-TW";
  $("#nativeLang").onchange = e => {
    const native = e.target.value;
    // Simplified and Traditional Chinese share the stored translations; any other change needs translating again
    const note = !(chinese(native) && chinese(lang.native));
    const ui = native in lang.uiOptions ? native : "en";
    switchLanguage($("#uiSeparate").checked ? { native } : { native, ui }, note);
  };
  $("#uiSeparate").onchange = e => {
    $("#uiLangRow").hidden = !e.target.checked;
    if (!e.target.checked && !follows(lang)) switchLanguage({ ui: lang.native in lang.uiOptions ? lang.native : "en" });
  };
  $("#uiLang").onchange = e => switchLanguage({ ui: e.target.value });
}

// ---------- 学习: a summary of 我的目标 (edited only there)
if ($("#levelSummary")) {
  const showLevel = () => {
    const p = studyProfile, r = markRange();
    $("#levelSummary").textContent = p.current === null && p.target === null
      ? "还没有设置。做一次 5 分钟测试，或者直接选分数。"
      : `现在 ${bandLabel(p.current)}${p.vocabSize ? `（约 ${p.vocabSize} 词）` : ""} → 目标 ${bandLabel(p.target)}。标出词频第 ${Math.round(r.lo)}–${Math.round(r.hi)} 位的词，每句最多 ${r.perCue} 个。`;
  };
  showLevel();
  window.addEventListener("profilechange", showLevel);
  api("/api/goals").then(g => {
    const q = g.quota;
    $("#quotaSummary").textContent = `「${g.stage.name}」阶段${g.stageMode === "manual" ? "（手动）" : ""} · 每天 ${q.newWords} 个新词 · 精听 ${q.listenMin} 分钟 · 听写 ${q.dictation} 句 · 精读 ${q.readMin} 分钟`;
  }).catch(() => {});
}

const usageGrid = $("#usageGrid");
if (usageGrid) {
  const PURPOSES = { subtitles: "字幕翻译", meanings: "单词释义", examples: "单词本例句", article: "分级文章",
    writing: "作文批改", speaking: "口语评分", interface: "界面翻译", other: "其他" };
  const tokens = n => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : String(n);
  const cost = r => r.cost >= 0.01 ? `约 ¥${r.cost.toFixed(2)}` : r.cost > 0 ? "不到 ¥0.01" : r.requests ? "只统计 token" : "¥0.00";
  const cell = (label, r) => `<div class="usage-cell"><span>${label}</span><b>${cost(r)}</b>
    <small>${r.requests} 次请求 · 输入 ${tokens(r.input)} · 输出 ${tokens(r.output)} token${r.timeouts ? ` · ${r.timeouts} 次超时` : ""}</small></div>`;
  api("/api/usage").then(u => {
    usageGrid.innerHTML = cell("今天", u.today) + cell("本月", u.month) + cell("全部", u.all);
    const rows = Object.entries(u.byPurpose).sort((a, b) => b[1].cost - a[1].cost || b[1].output - a[1].output);
    $("#usagePurposes").innerHTML = rows.length ? `<h4 class="usage-head">本月按用途</h4><div class="storage-list">${rows.map(([key, r]) => `
      <div class="usage-row"><span>${PURPOSES[key] || PURPOSES.other}</span>
        <span class="storage-meta">${r.requests} 次请求 · 输出 ${tokens(r.output)} token${r.reasoning ? ` · 其中思考 ${tokens(r.reasoning)}` : ""}</span>
        <b>${cost(r)}</b></div>`).join("")}</div>` : "";
  }).catch(error => { usageGrid.textContent = error.message; });
}

const storageList = $("#storageList");
if (storageList) {
  // an array, not an object: number-like keys would be reordered (480 before 720)
  const SHRINK_OPTIONS = [["720", "压缩到 720p"], ["480", "压缩到 480p"], ["audio", "只保留音频"]];
  const SHRINK = Object.fromEntries(SHRINK_OPTIONS);
  async function loadStorage() {
    const s = await api("/api/storage");
    $("#storageTotal").innerHTML = `<b>${fmtBytes(s.libraryBytes + s.articleBytes)}</b><span>其中视频 ${fmtBytes(s.videoBytes)} · ${s.videos.length} 个</span>`;
    storageList.innerHTML = s.videos.length ? s.videos.map(v => {
      const options = SHRINK_OPTIONS.filter(([mode]) => mode === "audio" ? !v.audioOnly : v.height > +mode);
      return `<div class="storage-item" data-id="${esc(v.id)}">
        <div class="storage-info">
          <a href="/player/${encodeURIComponent(v.id)}" class="storage-title">${esc(v.title)}</a>
          <span class="storage-meta">${v.audioOnly ? "只有音频" : `${v.height}p`} · ${fmtTime(v.duration)}</span>
        </div>
        <b class="storage-size">${fmtBytes(v.bytes)}</b>
        <div class="storage-actions">${options.length
          ? options.map(([mode, label]) => `<button type="button" class="btn" data-shrink="${mode}">${label}</button>`).join("")
          : `<span class="storage-meta">已经很小了</span>`}</div>
      </div>`;
    }).join("") : `<div class="empty">还没有视频。</div>`;
  }
  storageList.addEventListener("click", async event => {
    const btn = event.target.closest("[data-shrink]");
    if (!btn) return;
    const item = btn.closest(".storage-item");
    const mode = btn.dataset.shrink;
    const title = $(".storage-title", item).textContent;
    const warn = mode === "audio" ? "播放器里将只有声音、没有画面。" : "画面会变得没那么清楚。";
    if (!(await confirmDialog(`「${title}」${SHRINK[mode]}？`, { detail: `${warn}这一步不能撤销。`, ok: "压缩", danger: true }))) return;
    $$("button", item).forEach(b => { b.disabled = true; });
    try {
      const initial = await api(`/api/video/${encodeURIComponent(item.dataset.id)}/shrink`, { method: "POST", body: { mode } });
      const job = await waitForJob(initial.id, { onUpdate: current => {
        btn.textContent = current.stage === "queued" ? "排队中…" : `压缩中 ${Math.round(current.percent)}%`;
      } });
      toast(`已压缩：${fmtBytes(job.result.before)} → ${fmtBytes(job.result.after)}`);
    } catch (error) {
      alertDialog(error.message);
    }
    loadStorage();
  });
  loadStorage().catch(error => { $("#storageTotal").textContent = error.message; });
}

// ---------- 本地词典（固定朗文，只读状态）
const mdxList = $("#mdxDictList");
if (mdxList) {
  const mdxStatus = $("#mdxDictStatus");
  const STATUS_LABEL = {
    ready: "已就绪",
    unloaded: "待首次查询加载",
    missing: "文件缺失",
    error: "加载失败",
  };
  async function load() {
    const r = await api("/api/settings/dictionaries");
    const d = (r.dictionaries || [])[0];
    if (!d) {
      mdxList.textContent = "无法获取词典状态。";
      return;
    }
    if (typeof setMdxAvailable === "function") {
      setMdxAvailable(d.exists !== false);
    }
    const state = d.exists === false ? "missing" : d.status;
    mdxList.innerHTML = `
      <div class="storage-item">
        <div class="storage-info">
          <span class="storage-title">朗文当代英语词典英汉双解词典</span>
          <span class="storage-meta">固定路径：${esc(d.path)}</span>
          ${state === "error" && d.error ? `<span class="storage-meta">${esc(d.error)}</span>` : ""}
        </div>
        <span class="storage-meta" data-mdx-state="${esc(state || "unloaded")}">${esc(STATUS_LABEL[state] || STATUS_LABEL.unloaded)}</span>
      </div>`;
  }
  load().catch(error => {
    mdxList.textContent = "无法获取词典状态。";
    mdxStatus.textContent = error.message;
    mdxStatus.classList.add("err");
  });
}

const form = $("#translation");
if (form) {
  const controls = $("#settingsControls");
  const providerPicker = $("#providerPicker");
  const ownedProviders = $("#ownedProviders");
  const otherProviders = $("#otherProviders");
  const baseUrl = $("#baseUrl");
  const apiKey = $("#apiKey");
  const model = $("#model");
  const modelSelect = $("#modelSelect");
  const modelPicker = $("#modelPicker");
  const modelHint = $("#modelHint");
  const clearKey = $("#clearKey");
  let savedSettings;
  let provider;
  let modelsRequest;
  let modelsTimer;
  let keepModel = false;
  let committedAddress = "";
  let keyOnly = null;  // provider whose key is being saved for speech recognition, without switching translation

  function showMessage(message, error = false) {
    const status = $("#settingsStatus");
    status.textContent = message;
    status.classList.toggle("err", error);
  }

  function normalizeAddress(value) {
    return value.trim().replace(/\/+$/, "").replace(/\/chat\/completions$/, "").replace(/\/+$/, "");
  }

  function showModelInput(manual) {
    model.hidden = !manual;
    $("#modelLabel").htmlFor = manual ? "model" : "modelSelect";
  }

  function resetModelPicker() {
    clearTimeout(modelsTimer);
    modelsRequest?.abort();
    modelsRequest = null;
    modelPicker.hidden = true;
    showModelInput(true);
    modelHint.textContent = "";
  }

  async function refreshModels() {
    resetModelPicker();
    if (!provider) return;
    const address = normalizeAddress(baseUrl.value);
    if (!address || !baseUrl.validity.valid) {
      modelHint.textContent = "填写有效的 API 地址后可自动获取模型。";
      return;
    }
    const key = apiKey.value.trim();
    const canUseSavedKey = provider.hasApiKey && address === normalizeAddress(provider.baseUrl) && !clearKey.checked;
    if (clearKey.checked || (!key && !canUseSavedKey && provider.id !== "custom")) {
      modelHint.textContent = "填写 API Key 后可自动获取模型。";
      return;
    }

    const request = new AbortController();
    modelsRequest = request;
    modelHint.textContent = "正在获取模型…";
    try {
      const {models} = await api("/api/settings/models", {
        method: "POST",
        body: {provider: provider.id, baseUrl: address, apiKey: key},
        signal: request.signal,
      });
      if (request.signal.aborted) return;
      if (!models.length) {
        modelHint.textContent = "未找到可用于字幕翻译的文本模型。可以手动填写模型 ID。";
        return;
      }
      const placeholder = new Option("选择一个模型", "");
      placeholder.disabled = true;
      const manual = new Option("手动输入模型 ID…", "");
      modelSelect.replaceChildren(placeholder, ...models.map(({id, name}) => new Option(
        name && name.toLowerCase() !== id.toLowerCase() ? `${name} · ${id}` : id, id
      )), manual);
      const matches = models.some(({id}) => id === model.value.trim());
      const keepManual = !matches && keepModel && Boolean(model.value.trim());
      if (keepManual) manual.selected = true;
      else modelSelect.value = matches ? model.value.trim() : "";
      if (!keepManual) model.value = modelSelect.value;
      modelPicker.hidden = false;
      showModelInput(keepManual);
      modelHint.textContent = keepManual
        ? "当前模型未出现在列表中。可以保留手动输入，或从列表重新选择。"
        : `已筛出 ${models.length} 个文本模型。`;
    } catch (error) {
      if (!request.signal.aborted) modelHint.textContent = `${error.message} 可以手动填写模型 ID。`;
    }
  }

  function scheduleModels() {
    resetModelPicker();
    modelsTimer = setTimeout(refreshModels, 450);
  }

  // A provider is "owned" once it has a saved key (custom APIs may need no key: a saved address and model is enough).
  const isOwned = item => item.hasApiKey || (item.id === "custom" && item.hasSavedModel && Boolean(item.baseUrl));
  const modelLists = {};  // provider id → [{id, name}] from the provider, for the inline model menu
  let editing = null;     // owned provider whose address / key form is open via 修改

  // Close the form without saving: the selection goes back to the provider in use.
  function closeForm() {
    editing = null;
    keyOnly = null;
    showMessage("");
    form.elements.engine.value = activeValue(savedSettings);
    updateProvider();
  }

  function activeValue(settings) {
    return settings.engine === "api" ? settings.provider : "local";
  }

  // The address / key / model form appears only when something has to be filled in:
  // a provider you don't own yet, or an owned one you chose to 修改.
  function updateProvider() {
    const selected = form.elements.engine.value;
    provider = savedSettings.providers.find(item => item.id === selected);
    const showForm = Boolean(provider) && (!isOwned(provider) || editing === provider.id);
    $("#keyOnlyHelp").hidden = !(showForm && keyOnly === provider.id);
    $("#saveApi").textContent = showForm && keyOnly === provider.id ? "保存密钥" : "保存 API 设置";
    const formBox = $("#providerForm");
    formBox.hidden = !showForm;
    $("#cancelEdit").hidden = !showForm;
    $$(".provider-option").forEach(row => row.classList.toggle("open", showForm && row.dataset.id === selected));
    for (const input of $$("#apiFields input")) input.disabled = !showForm;
    if (showForm) {
      $(`.provider-option[data-id="${selected}"]`)?.after(formBox);
      baseUrl.value = provider.baseUrl;
      committedAddress = normalizeAddress(baseUrl.value);
      model.value = provider.model;
      keepModel = provider.hasSavedModel;
      apiKey.value = "";
      clearKey.checked = false;
      $("#removeKey").hidden = !provider.hasApiKey;
      $("#keyHint").textContent = provider.hasApiKey
        ? "此服务商的密钥已保存。沿用相同地址时，留空即可继续使用。"
        : "密钥保存在这台电脑上。";
      const consoleLink = $("#providerConsole");
      consoleLink.hidden = !provider.console;
      if (provider.console) consoleLink.href = provider.console;
      refreshModels();
    } else {
      resetModelPicker();
    }
  }

  function modelLabel({id, name}) {
    if (!name) return id;
    const pretty = name.replace(/[-_]+/g, " ");  // "DeepSeek-V4-Pro" → "DeepSeek V4 Pro"
    return name.toLowerCase() === id.toLowerCase() ? pretty : `${pretty} · ${id}`;
  }

  function fillModelMenu(select, item) {
    const models = [...(modelLists[item.id] || [])];
    if (item.model && !models.some(m => m.id === item.model)) models.unshift({id: item.model, name: ""});
    select.replaceChildren(...models.map(m => new Option(modelLabel(m), m.id)));
    select.value = item.model;
  }

  async function loadModelList(item, select) {
    if (modelLists[item.id]) return;
    try {
      const {models} = await api("/api/settings/models", {method: "POST", body: {provider: item.id, baseUrl: item.baseUrl}});
      modelLists[item.id] = models;
      if (select.isConnected) fillModelMenu(select, item);
    } catch { /* keep just the saved model */ }
  }

  // Owned providers and 本地翻译 switch at once, like the picker on the import page.
  async function quickSave(body, label) {
    controls.disabled = true;
    showMessage("正在切换…");
    try {
      render(await api("/api/settings", {method: "POST", body}));
      showMessage(`已切换为 ${label}，将用于下一次翻译。`);
    } catch (error) {
      showMessage(error.message, true);
      render(savedSettings);
    } finally {
      controls.disabled = false;
    }
  }

  function createProviderOption(item) {
    const {id, name} = item;
    const owned = id === "local" || isOwned(item);
    const row = document.createElement("div");
    row.className = "provider-option";
    row.dataset.id = id;
    const main = document.createElement("label");
    main.className = "provider-main";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "engine";
    radio.value = id;
    const title = document.createElement("span");
    title.className = "provider-name";
    title.textContent = name;
    main.append(radio, title);
    row.append(main);
    // The row is a switch: clicking it again while its form is open closes the form.
    main.addEventListener("click", event => {
      const formBox = $("#providerForm");
      if (radio.checked && !formBox.hidden && formBox.previousElementSibling === row) {
        event.preventDefault();
        closeForm();
      }
    });
    if (!owned) {
      const chevron = document.createElement("span");
      chevron.className = "provider-chevron";
      chevron.setAttribute("aria-hidden", "true");
      main.append(chevron);
    }
    if (id === activeValue(savedSettings)) {
      const badge = document.createElement("span");
      badge.className = "provider-badge";
      badge.textContent = "正在使用";
      main.append(badge);
    }
    if (owned && id !== "local") {
      const wrap = document.createElement("span");
      wrap.className = "select-wrap provider-model";
      const select = document.createElement("select");
      select.className = "btn";
      select.setAttribute("aria-label", `${name} 使用的模型`);
      fillModelMenu(select, item);
      select.onchange = () => {
        radio.checked = true;
        quickSave({engine: "api", provider: id, model: select.value}, select.selectedOptions[0].text.split(" · ")[0]);
      };
      wrap.append(select);
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn ghost provider-edit";
      edit.textContent = "修改";
      edit.title = "修改地址或 API Key";
      edit.onclick = () => {
        editing = editing === id ? null : id;
        radio.checked = true;
        showMessage("");
        updateProvider();
      };
      row.append(wrap, edit);
      loadModelList(item, select);
    }
    return row;
  }

  function render(settings) {
    savedSettings = settings;
    editing = null;
    controls.append($("#providerForm"));  // park the form before rebuilding the rows
    const owned = settings.providers.filter(isOwned);
    const others = settings.providers.filter(item => !isOwned(item));
    ownedProviders.replaceChildren(...owned.map(createProviderOption), createProviderOption({id: "local", name: "本地翻译（离线）"}));
    otherProviders.replaceChildren(...others.map(createProviderOption));
    otherProviders.closest(".provider-box").hidden = !others.length;
    form.elements.engine.value = activeValue(settings);
    updateProvider();
  }

  async function submit(test) {
    if (controls.disabled || !form.reportValidity()) return;
    const selection = form.elements.engine.value;
    const body = {engine: selection === "local" ? "local" : "api"};
    if (body.engine === "api") {
      if (keyOnly === selection) body.keepActive = true;
      else if (!model.value.trim()) {
        showMessage("请选择或填写模型名称。", true);
        (model.hidden ? modelSelect : model).focus();
        return;
      }
      body.provider = selection;
      body.baseUrl = baseUrl.value;
      body.model = model.value;
      body.apiKey = apiKey.value;
      body.clearKey = !test && clearKey.checked;
    }
    controls.disabled = true;
    showMessage(test ? "正在测试连接…" : "正在保存…");
    try {
      const settings = await api(test ? "/api/settings/test" : "/api/settings", {method: "POST", body});
      const savedKey = !test && body.keepActive;
      if (!test) { keyOnly = null; render(settings); }  // a newly saved provider moves to 已拥有 and the form closes
      showMessage(test ? "连接成功，可以保存设置。" : savedKey ? "密钥已保存，语音识别可以用了；翻译仍用原来的服务商。" : "设置已保存，将用于下一次翻译。");
      if (!test) window.dispatchEvent(new Event("providerschange"));
    } catch (error) {
      showMessage(error.message, true);
    } finally {
      controls.disabled = false;
    }
  }

  baseUrl.oninput = () => {
    const address = normalizeAddress(baseUrl.value);
    if (address !== committedAddress) apiKey.value = "";
    committedAddress = address;
    scheduleModels();
  };
  apiKey.oninput = scheduleModels;
  clearKey.onchange = refreshModels;
  model.oninput = () => { keepModel = true; };
  modelSelect.onchange = () => {
    keepModel = true;
    showModelInput(!modelSelect.value);
    if (modelSelect.value) {
      model.value = modelSelect.value;
      modelHint.textContent = "";
    } else {
      modelHint.textContent = "填写服务商提供的模型 ID。";
      model.focus();
    }
  };
  providerPicker.onchange = event => {
    if (event.target.name !== "engine") return;  // the inline model menus save on their own
    showMessage("");
    editing = null;
    const choice = event.target.value;
    const item = savedSettings.providers.find(entry => entry.id === choice);
    keyOnly = null;
    if (choice === "local") return quickSave({engine: "local"}, "本地翻译");
    if (item && isOwned(item) && !item.model) { editing = choice; return updateProvider(); }  // a key saved for recognition: pick a model first
    if (item && isOwned(item)) return quickSave({engine: "api", provider: choice, model: item.model}, item.name);
    updateProvider();  // not owned yet: open the form under this row
  };
  $("#cancelEdit").onclick = closeForm;
  // 语音识别 → "填写 Groq 的 Key": the same form, saving only the key
  window.openProviderKey = id => {
    if (!savedSettings) return;
    keyOnly = id;
    editing = id;
    showMessage("");
    form.elements.engine.value = id;
    updateProvider();
    $("#providerForm").scrollIntoView({ block: "center", behavior: "smooth" });
    setTimeout(() => apiKey.focus(), 400);
  };
  $("#testApi").onclick = () => submit(true);
  form.onsubmit = event => { event.preventDefault(); submit(false); };
  api("/api/settings").then(settings => {
    render(settings);
    if (window._renderProxySetting) window._renderProxySetting(settings.proxy || "");
    controls.disabled = false;
  }).catch(error => showMessage(error.message, true));
}

if ($("#proxyForm")) {
  const mode = $("#proxyMode");
  const urlRow = $("#proxyUrlRow");
  const urlInput = $("#proxyUrl");
  const statusEl = $("#proxyStatus");
  const showProxyStatus = (msg, err) => {
    statusEl.textContent = msg;
    statusEl.classList.toggle("err", !!err);
  };
  const syncProxyUi = () => {
    urlRow.hidden = mode.value !== "custom";
  };
  window._renderProxySetting = value => {
    const v = String(value || "").trim();
    if (v === "direct") {
      mode.value = "direct";
      urlInput.value = "";
    } else if (v) {
      mode.value = "custom";
      urlInput.value = v;
    } else {
      mode.value = "";
      urlInput.value = "";
    }
    syncProxyUi();
  };
  mode.addEventListener("change", () => {
    syncProxyUi();
    showProxyStatus("");
    if (mode.value === "custom") urlInput.focus();
  });
  $("#proxyForm").addEventListener("submit", async event => {
    event.preventDefault();
    const proxy = mode.value === "custom" ? urlInput.value.trim() : mode.value;
    if (mode.value === "custom" && !proxy) {
      showProxyStatus("请填写代理地址", true);
      urlInput.focus();
      return;
    }
    const btn = $("#proxySaveBtn");
    btn.disabled = true;
    showProxyStatus("正在保存…");
    try {
      const updated = await api("/api/settings/proxy", { method: "POST", body: { proxy } });
      window._renderProxySetting(updated.proxy || "");
      showProxyStatus("已保存");
      toast("代理设置已保存");
    } catch (err) {
      showProxyStatus(err.message || "保存失败", true);
    } finally {
      btn.disabled = false;
    }
  });
}

// ---------- 语音识别: local model size, cloud recognition
if ($("#asrEngine")) {
  const SIZE_LABEL = { base: "基础模型", small: "小模型", medium: "中模型", large: "大模型" };
  const SIZE_OPTION = { base: "基础 · 最快", small: "小 · 快", medium: "中 · 较准", large: "大 · 最准" };
  const SHORT = { base: "基础", small: "小", medium: "中", large: "大" };
  let asr = null, timer = null;
  const status = (msg, err) => { $("#asrStatus").textContent = msg; $("#asrStatus").classList.toggle("err", !!err); };
  const render = s => {
    asr = s;
    clearTimeout(timer);
    const l = s.local;
    $("#asrEngine").value = s.engine;
    $("#asrModel").replaceChildren(new Option(`自动 · ${SHORT[l.using]}`, "auto"),
      ...Object.keys(l.sizes).map(k => new Option(SIZE_OPTION[k], k)));
    $("#asrModel").value = s.model;
    const d = l.download;
    $("#asrModelHint").textContent = l.override ? `环境变量 ECHOLOOP_WHISPER 指定了模型：${l.override}`
      : d.status === "downloading" ? `正在后台下载${SIZE_LABEL[d.size]}… ${d.percent ?? 0}%`
      : d.status === "error" ? `下载失败：${d.error}`
      : l.gpu ? "这台电脑能快速运行大模型。选「自动」时先用小模型，大模型在后台下载好后自动换上"
      : "这台电脑没有可用的显卡，「自动」用小模型；想更准可以选中模型，识别会慢一些";
    const target = s.model === "auto" ? l.target : s.model;
    $("#asrDownload").hidden = l.sizes[target].downloaded || d.status === "downloading";
    $("#asrDownload").dataset.size = target;
    $("#asrSizes").innerHTML = Object.entries(l.sizes).map(([k, v]) =>
      `<span class="${v.downloaded ? "ok" : ""}">${SHORT[k]} · ${v.mb >= 1000 ? (v.mb / 1000).toFixed(1) + " GB" : v.mb + " MB"} · ${v.downloaded ? "已下载" : "未下载"}</span>`).join("");
    $("#cloudForm").hidden = s.engine !== "cloud" && !editingCloud;
    $("#cloudProvider").replaceChildren(...s.providers.map(p => new Option(p.name + (p.hasKey ? " · 已填 Key" : ""), p.id)));
    $("#cloudProvider").value = s.provider;
    fillCloud();
    if (d.status === "downloading") timer = setTimeout(load, 2000);
  };
  let editingCloud = false;
  const fillCloud = () => {
    const p = asr.providers.find(x => x.id === $("#cloudProvider").value);
    const same = p.id === asr.provider;
    $("#cloudModel").value = same ? asr.cloudModel : p.model;
    $("#cloudKeyState").innerHTML = p.id === "custom"
      ? `用「服务商与密钥」里自定义 API 的地址${p.baseUrl ? `：<code>${esc(p.baseUrl)}</code>` : "（还没有填写）"}。 <button type="button" class="linkbtn" data-provider-key="custom">${p.baseUrl ? "修改" : "去填写"}</button>`
      : p.hasKey ? `用「服务商与密钥」里 ${esc(p.name)} 的 API Key ✓ <button type="button" class="linkbtn" data-provider-key="${p.id}">修改</button>`
      : `还没有 ${esc(p.name)} 的 API Key。 <button type="button" class="linkbtn" data-provider-key="${p.id}">在「服务商与密钥」里填写</button>`;
  };
  const load = () => api("/api/asr").then(render).catch(e => status(e.message, true));
  const save = async body => {
    try { render(await api("/api/asr", { method: "POST", body })); status("已保存"); return true; }
    catch (e) { status(e.message, true); return false; }
  };
  $("#asrModel").onchange = () => save({ model: $("#asrModel").value });
  $("#asrEngine").onchange = async () => {
    if ($("#asrEngine").value === "cloud") {
      const p = asr.providers.find(x => x.id === asr.provider);
      if (!p.hasKey && p.id !== "custom") { editingCloud = true; $("#cloudForm").hidden = false; status("先在「服务商与密钥」里填写这个服务商的 API Key，再保存。"); return; }
    }
    editingCloud = false;
    save({ engine: $("#asrEngine").value });
  };
  $("#cloudProvider").onchange = fillCloud;
  $("#cloudKeyState").onclick = e => { const b = e.target.closest("[data-provider-key]"); if (b) window.openProviderKey?.(b.dataset.providerKey); };
  window.addEventListener("providerschange", () => { const keep = $("#cloudProvider").value; load().then(() => { if (asr) { $("#cloudProvider").value = keep; fillCloud(); } }); });
  $("#asrDownload").onclick = async () => { render(await api("/api/asr/download", { method: "POST", body: { size: $("#asrDownload").dataset.size } })); };
  $("#cloudForm").onsubmit = async e => {
    e.preventDefault();
    if (await save({ engine: "cloud", provider: $("#cloudProvider").value, cloudModel: $("#cloudModel").value })) editingCloud = false;
  };
  load();
}

// ---------- 手机访问: LAN mode
if ($("#lanSwitch")) {
  const show = s => {
    $("#lanSwitch").checked = s.lan;
    $("#lanRestart").hidden = !s.needsRestart;
    $("#lanBox").hidden = !(s.lan && s.running && s.url);
    if (s.lan && s.running && s.url) {
      $("#lanUrl").textContent = s.url;
      $("#lanQr").src = `/api/network/qr.svg?t=${Date.now()}`;
      $("#lanOthers").hidden = !s.others.length;
      $("#lanOthers").textContent = `手机打不开时，把地址里的 ${s.ip} 换成：${s.others.map(u => new URL(u).hostname).join("、")}`;
    }
    $("#lanStatus").textContent = s.lan && !s.ip ? "没有找到这台电脑的局域网地址，请确认已经连上 Wi-Fi。" : "";
  };
  const load = () => api("/api/network").then(show).catch(e => { $("#lanStatus").textContent = e.message; });
  $("#lanSwitch").onchange = async () => show(await api("/api/network", { method: "POST", body: { lan: $("#lanSwitch").checked } }));
  $("#lanNewKey").onclick = async () => {
    if (!await confirmDialog("换一个访问密钥吗？", { detail: "已经扫过码的手机需要重新扫码。" })) return;
    show(await api("/api/network", { method: "POST", body: { lan: true, newKey: true } }));
  };
  $("#lanRestartBtn").onclick = async () => {
    $("#lanRestartBtn").disabled = true;
    await api("/api/restart", { method: "POST" }).catch(() => {});
    for (let i = 0; i < 40; i++) {
      await new Promise(r => setTimeout(r, 500));
      try { await api("/api/version"); break; } catch { /* still restarting */ }
    }
    $("#lanRestartBtn").disabled = false;
    load();
  };
  load();
}

// ---------- 备份
if ($("#backupFolder")) {
  const status = (msg, err) => { $("#backupStatus").textContent = msg; $("#backupStatus").classList.toggle("err", !!err); };
  const show = s => {
    $("#backupFolder").value = s.folder;
    $("#backupKeep").value = s.keep;
    $("#backupLast").textContent = s.lastError ? `上次自动备份失败：${s.lastError}`
      : s.last ? `上次备份：${new Date(s.last * 1000).toLocaleString()}${s.files.length ? ` · 文件夹里有 ${s.files.length} 份` : ""}` : "还没有自动备份过。";
    $("#backupSuggest").innerHTML = s.suggestions.length ? `<span class="muted">这台电脑上的同步文件夹：</span>` +
      s.suggestions.map(x => `<button type="button" class="btn" data-path="${esc(x.path)}">${esc(x.label)}</button>`).join("") : "";
  };
  const load = () => api("/api/backup").then(show).catch(e => status(e.message, true));
  $("#withVideos").onchange = () => { $("#exportBtn").href = `/api/backup/export${$("#withVideos").checked ? "?videos=1" : ""}`; };
  $("#backupSuggest").onclick = e => { const b = e.target.closest("[data-path]"); if (b) $("#backupFolder").value = b.dataset.path; };
  $("#autoForm").onsubmit = async e => {
    e.preventDefault();
    const folder = $("#backupFolder").value.trim();
    try {
      show(await api("/api/backup/settings", { method: "POST", body: { folder, keep: Number($("#backupKeep").value) || 10 } }));
      status(folder ? "已保存。每天会自动备份一次。" : "已关闭自动备份。");
    } catch (err) {
      if (folder && err.status === 404 && await confirmDialog("这个文件夹还不存在，要新建吗？", { detail: folder })) {
        try { await api("/api/backup/mkdir", { method: "POST", body: { folder } }); return $("#autoForm").requestSubmit(); }
        catch (e2) { return status(e2.message, true); }
      }
      status(err.message, true);
    }
  };
  $("#backupNow").onclick = async () => {
    $("#backupNow").disabled = true;
    status("正在备份…");
    try { show(await api("/api/backup/now", { method: "POST" })); status("备份好了。"); }
    catch (e) { status(e.message, true); }
    finally { $("#backupNow").disabled = false; }
  };
  $("#restoreBtn").onclick = () => $("#restoreFile").click();
  $("#restoreFile").onchange = async () => {
    const file = $("#restoreFile").files[0];
    $("#restoreFile").value = "";
    if (!file) return;
    if (!await confirmDialog(`用「${file.name}」恢复吗？`, { detail: "备份里的文件会替换现在的同名文件，被替换的文件会先另存到 data/backups 文件夹。", ok: "恢复" })) return;
    status("正在恢复…");
    try {
      const r = await fetch("/api/backup/import", { method: "POST", headers: { "content-type": "application/zip" }, body: file });
      const out = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(out.error || `请求失败 ${r.status}`);
      status(`已恢复 ${out.restored} 个文件${out.keptAside ? `，原来的 ${out.keptAside} 个文件另存在 ${out.asideFolder}` : ""}。刷新页面就能看到。`);
    } catch (e) { status(e.message, true); }
  };
  load();
}

if ($("#metadataServices") && groupId === "services") {
  const META_AUTO_KEY = "echoloop.metadataServices.autoCheck";
  const META_CACHE_KEY = "echoloop.metadataServices.lastHealth";
  const STALE_MS = 5 * 60 * 1000;
  const INTERVAL_MS = 30 * 60 * 1000;
  const STATUS_TEXT = {
    available: "可用",
    slow: "较慢",
    rate_limited: "限流冷却",
    unavailable: "不可用",
    invalid_response: "响应异常",
    http_error: "HTTP 错误",
  };
  let metaTimer = null;
  let metaChecking = false;

  const autoEnabled = () => {
    try { return localStorage.getItem(META_AUTO_KEY) !== "0"; } catch { return true; }
  };
  const readCachedHealth = () => {
    try {
      const raw = localStorage.getItem(META_CACHE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch { return null; }
  };
  const formatCheckedTime = iso => {
    if (!iso) return "—";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? "—" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  };
  const renderHealth = payload => {
    const list = $("#metadataServicesList");
    if (!payload || !Array.isArray(payload.services) || !payload.services.length) {
      list.textContent = "尚未检查";
      return;
    }
    list.innerHTML = payload.services.map(item => {
      const roleLabel = item.role === "primary" ? "主数据源" : "备用数据源";
      const statusLabel = STATUS_TEXT[item.status] || item.status || "未知";
      const latency = typeof item.elapsedMs === "number" ? `${item.elapsedMs} ms` : "—";
      const checked = formatCheckedTime(item.checkedAt || payload.checkedAt);
      const detail = item.status === "available" || item.status === "slow"
        ? `HTTP ${item.httpStatus || 200}`
        : [item.httpStatus ? `HTTP ${item.httpStatus}` : "", item.message || ""].filter(Boolean).join(" · ") || "连接失败";
      return `<div class="metadata-service-row">
        <div class="metadata-service-main">
          <strong>${esc(item.name || item.provider)}</strong>
          <span class="metadata-role-tag">${roleLabel}</span>
        </div>
        <div class="metadata-service-meta">
          <span class="metadata-status-badge status-${esc(item.status || "unavailable")}">${esc(statusLabel)}</span>
          <span>耗时 ${esc(latency)}</span>
          <span>检查于 ${esc(checked)}</span>
          <span class="metadata-service-detail">${esc(detail)}</span>
        </div>
      </div>`;
    }).join("");
  };
  const isStale = payload => {
    if (!payload || !payload.checkedAt) return true;
    const t = Date.parse(payload.checkedAt);
    return Number.isNaN(t) || (Date.now() - t > STALE_MS);
  };
  async function runHealthCheck(manual = false) {
    if (metaChecking) return;
    metaChecking = true;
    const btn = $("#metadataCheckBtn");
    btn.disabled = true;
    if (manual) btn.textContent = "检查中…";
    try {
      const data = await api("/api/metadata-services/health");
      try { localStorage.setItem(META_CACHE_KEY, JSON.stringify(data)); } catch {}
      renderHealth(data);
    } catch (err) {
      if (manual) toast(err.message || "检查失败");
    } finally {
      metaChecking = false;
      btn.disabled = false;
      btn.textContent = "立即检查全部";
    }
  }
  function stopMetaTimer() {
    if (metaTimer) {
      clearInterval(metaTimer);
      metaTimer = null;
    }
  }
  function syncMetaSchedule() {
    stopMetaTimer();
    if (!autoEnabled() || document.hidden) return;
    if (isStale(readCachedHealth())) runHealthCheck(false);
    metaTimer = setInterval(() => {
      if (!document.hidden && autoEnabled()) runHealthCheck(false);
    }, INTERVAL_MS);
  }

  const autoBox = $("#metadataAutoCheck");
  autoBox.checked = autoEnabled();
  renderHealth(readCachedHealth());
  autoBox.addEventListener("change", () => {
    try { localStorage.setItem(META_AUTO_KEY, autoBox.checked ? "1" : "0"); } catch {}
    syncMetaSchedule();
    toast(autoBox.checked ? "已开启自动检查" : "已关闭自动检查");
  });
  $("#metadataCheckBtn").addEventListener("click", () => runHealthCheck(true));
  document.addEventListener("visibilitychange", syncMetaSchedule);
  window.addEventListener("pagehide", stopMetaTimer);
  syncMetaSchedule();
}
