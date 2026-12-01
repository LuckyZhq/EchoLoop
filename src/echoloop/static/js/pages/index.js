import { subscribeJob } from "/static/js/shared/jobs.js";

const STEPS = ["读取视频信息", "下载视频", "获取英文字幕", "翻译字幕", "标注重点"];
let importing = false;

function setImporting(active) {
  importing = active;
  $$("#form input, #form button, #form select").forEach(control => { control.disabled = active; });
  $("#goLabel").textContent = active ? "处理中…" : "开始导入";
}

function statusBadge(v) {
  const st = v.translationStatus;
  if (st === "none") return `<span class="tr-badge warn" title="${esc(v.translationFallbackReason || "尚未生成中文译文")}">未翻译</span>`;
  if (st === "partial_none") return `<span class="tr-badge warn" title="${esc(v.translationFallbackReason || "部分句子尚未翻译")}">部分未翻译</span>`;
  if (st === "local") return `<span class="tr-badge local">本地翻译</span>`;
  if (st === "partial_local") return `<span class="tr-badge local" title="${esc(v.translationFallbackReason || "部分句子已自动改用本地翻译")}">部分本地</span>`;
  return "";
}

async function loadLibrary() {
  await loadLanguage();
  const items = await api("/api/library");
  $("#libCount").textContent = items.length ? `${items.length} 个视频` : "";
  $("#lib").innerHTML = items.length ? items.map(v => {
    const canRetranslate = ["none", "partial_none", "local", "partial_local"].includes(v.translationStatus);
    return `
    <article class="card">
      <a class="card-link" href="/player/${encodeURIComponent(v.id)}">
        <div class="thumb">${v.thumbnail ? `<img src="${esc(v.thumbnail)}" alt="" loading="lazy">` : ""}
          <span class="duration">${fmtTime(v.duration)}</span>
        </div>
        <div class="body">
          <div class="t">${esc(v.title)}${statusBadge(v)}</div>
          ${v.preview ? `<div class="preview-note" title="这个视频要登录会员才能看全，没登录时平台只给试看片段">仅试看片段 · 完整 ${fmtTime(v.preview.full)}</div>` : ""}
          <div class="meta">${v.cueCount} 句字幕 · ${v.phraseCount} 个重点短语${v.bytes ? ` · ${v.bytes >= 1e9 ? (v.bytes / 1e9).toFixed(1) + " GB" : Math.max(1, Math.round(v.bytes / 1e6)) + " MB"}` : ""}</div>
        </div>
      </a>
      <div class="card-foot">
        <span class="source-chip" title="英文字幕：${v.subtitleSource === "whisper" ? "视频没有人工字幕，由本机 Whisper 听写识别" : "使用视频平台提供的人工字幕"}。中文：由所选的翻译模型生成。"><span>英文：${v.subtitleSource === "whisper" ? "本机识别" : "平台字幕"}</span><span>${esc(translationName(v.lang))}：${esc(v.translationStatus === "none" ? "未翻译" : translationLabel(v.translator, v.translatorModel, v.aligned))}</span></span>
        <div class="card-actions">
          ${canRetranslate ? `<button type="button" class="retranslate-card" data-id="${esc(v.id)}" data-count="${v.cueCount}" data-title="${esc(v.title)}">重新翻译</button>` : ""}
          <button type="button" class="del" data-id="${esc(v.id)}" aria-label="删除 ${esc(v.title)}">删除</button>
        </div>
      </div>
    </article>`;
  }).join("") : `<div class="empty">还没有视频。导入后，视频会出现在这里。</div>`;
}

$("#lib").addEventListener("click", async e => {
  const rt = e.target.closest(".retranslate-card");
  if (rt) {
    e.preventDefault();
    if (importing) return;
    const vid = rt.dataset.id;
    const count = Number(rt.dataset.count) || 0;
    if (!(await confirmRetranslate(count, rt.dataset.title || "这个视频"))) return;
    setImporting(true);
    try {
      const j = await api(`/api/video/${encodeURIComponent(vid)}/retranslate`, { method: "POST" });
      renderJob(j);
      poll(j.id, { stayOnPage: true });
    } catch (err) {
      setImporting(false);
      $("#formErr").textContent = err.message;
    }
    return;
  }
  const btn = e.target.closest(".del");
  if (!btn) return;
  e.preventDefault();
  if (!(await confirmDialog("确定删除这个视频及其字幕吗？", { detail: "错句和收藏的词句会保留，连同这几句的原声。", ok: "删除", danger: true }))) return;
  await api(`/api/video/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
  loadLibrary();
});

function renderJob(j) {
  const logOpen = $("#job details")?.open;
  const idx = j.stageIndex;
  const steps = STEPS.map((s, i) => {
    const done = j.stage === "done" || i < idx;
    return `<li class="step${done ? " done" : i === idx ? " cur" : ""}"${i === idx ? ' aria-current="step"' : ""}><span class="step-icon" aria-hidden="true">${done ? "✓" : ""}</span>${s}</li>`;
  }).join("");
  const pct = j.stage === "done" ? 100 : j.stage === "error" ? 0 : Math.round(((Math.max(idx, 0) + (j.percent || 0) / 100) / STEPS.length) * 100);
  const status = j.stage === "queued" ? "排队中 · 本机会依次处理任务"
    : j.stage === "transcribe" ? "获取英文字幕 · 本地语音识别可能需要几分钟"
    : j.stageLabel;
  let notice = "";
  if (j.stage === "done" && j.translationFallbackReason) {
    const isEmpty = j.translationStatus === "none" || j.translationStatus === "partial_none";
    const msg = isEmpty
      ? `API 与本地翻译均未成功（${j.translationFallbackReason}），已导入视频与英文字幕，可点击「重新翻译」补充中文。`
      : `API 翻译未成功（${j.translationFallbackReason}），已自动改用本地翻译完成导入。`;
    notice = `<div class="job-notice warn" role="status"><span>${esc(msg)}</span><div class="job-notice-actions">${j.videoId ? `<a class="btn" href="/player/${encodeURIComponent(j.videoId)}">打开视频</a>` : ""}<a class="btn ghost" href="/settings/services#translation">翻译设置</a></div></div>`;
  }
  $("#job").innerHTML = `
    <div class="job">
      <div class="job-heading">
        <div class="title">${esc(j.title || j.url)}</div>
        <p class="job-status" role="status">${esc(status)}</p>
      </div>
      <div class="bar" role="progressbar" aria-label="导入进度" aria-valuenow="${pct}"><div style="width:${pct}%"></div></div>
      <ol class="steps">${steps}</ol>
      ${notice}
      ${j.error ? `<div class="err" style="margin-top:10px">${esc(j.error)}</div>` : ""}
      ${j.exists ? `<div class="hint">已在资料库中。<a href="#" id="redo">覆盖并重新处理</a></div>` : ""}
      <details class="log" ${j.error || logOpen ? "open" : ""}><summary>处理日志</summary><pre>${esc(j.log.join("\n"))}</pre></details>
    </div>`;
  const redo = $("#redo");
  if (redo) redo.onclick = e => { e.preventDefault(); start(j.url, true); };
}

function poll(id, opts = {}) {
  return subscribeJob(id, {
    onUpdate: j => {
      $("#formErr").textContent = "";
      renderJob(j);
    },
    onDone: j => {
      setImporting(false);
      loadLibrary();
      if (opts.stayOnPage) {
        toast("已重新翻译");
        return;
      }
      if (j.translationFallbackReason) return;
      const playerUrl = `/player/${encodeURIComponent(j.videoId)}`;
      if (!j.exists) location.href = playerUrl;
      else setTimeout(() => { if (!importing) location.href = playerUrl; }, 700);
    },
    onError: e => {
      if (e.job) {
        setImporting(false);
      } else if (e.status === 404) {
        $("#job").replaceChildren();
        $("#formErr").textContent = "这次处理记录已失效，可以重新开始。";
        setImporting(false);
      } else {
        $("#formErr").textContent = "暂时连不上本地服务，正在重试…";
      }
    },
  });
}

async function start(url, overwrite = false) {
  if (importing) return;
  $("#formErr").textContent = "";
  url = (url || "").trim();
  if (!/^https?:\/\//i.test(url)) { $("#formErr").textContent = "请粘贴以 http(s):// 开头的视频链接"; return; }
  setImporting(true);
  try {
    const j = await api("/api/import", { method: "POST", body: { url, quality: readPreference("quality"), overwrite } });
    renderJob(j);
    poll(j.id);
  } catch (e) {
    setImporting(false);
    $("#formErr").textContent = e.message;
  }
}

$("#form").addEventListener("submit", e => { e.preventDefault(); start($("#url").value); });
$("#url").addEventListener("paste", () => setTimeout(() => {
  const v = $("#url").value.trim();
  if (/^https?:\/\/\S+$/i.test(v)) start(v);
}, 50));
$("#pasteBtn").addEventListener("click", async () => {
  try {
    const t = (await navigator.clipboard.readText()).trim();
    $("#url").value = t;
    if (/^https?:\/\//i.test(t)) start(t); else $("#formErr").textContent = "剪贴板里不是链接";
  } catch { $("#formErr").textContent = "浏览器不允许读取剪贴板，请直接在输入框按 ⌘V"; }
});

function showImportQuality() {
  const quality = readPreference("quality");
  $("#importQuality").textContent = preferenceOptions.quality.find(([value]) => value === quality)[1];
}

showImportQuality();
window.addEventListener("pageshow", showImportQuality);
window.addEventListener("storage", event => {
  if (event.key === null || event.key === "quality") showImportQuality();
});
// ---------- translation model picker (saved into Settings, used by the next import)
const MANAGE = "__manage";
let translatorState = null;

// Every model of every configured provider is listed, so switching e.g. DeepSeek Flash → Pro is one click.
const modelCache = {};  // provider id → [{id, name}] fetched from the provider's model list
try { Object.assign(modelCache, JSON.parse(sessionStorage.getItem("translatorModels") || "{}")); } catch { /* ignore */ }

function translatorValue(settings) {
  return settings.engine === "api" ? `${settings.provider}|${settings.model}` : "local";
}

function translatorLabel(provider, model, apiName = "") {
  const { id, name, baseUrl } = provider;
  const officialDeepSeek = id === "deepseek" && /^https:\/\/api\.deepseek\.com(?:\/v1)?\/?$/.test(baseUrl);
  // DeepSeek documents these API IDs as aliases for V4.1 Flash.
  if (officialDeepSeek && ["deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"].includes(model)) {
    return "DeepSeek V4.1 Flash";
  }
  if (apiName && apiName !== model) return apiName.replace(/[-_]+/g, " ");
  return `${name.split(" · ")[0].replace(/ API$/, "")} · ${model}`;
}

function usableProviders(settings) {
  return settings.providers.filter(p => p.baseUrl && p.model && (p.hasApiKey || p.id === "custom"));
}

function renderTranslator(settings) {
  translatorState = settings;
  const usable = usableProviders(settings);
  const options = [new Option("本地翻译（离线）", "local")];
  for (const p of usable) {
    const current = p.id === settings.provider && settings.engine === "api" ? settings.model : p.model;
    const models = [...(modelCache[p.id] || [])];
    for (const id of [p.model, current]) if (id && !models.some(m => m.id === id)) models.unshift({ id, name: "" });
    const group = usable.length > 1 ? document.createElement("optgroup") : null;
    if (group) group.label = p.name.split(" · ")[0].replace(/ API$/, "");
    for (const m of models.slice(0, 16)) {
      const option = new Option(translatorLabel(p, m.id, m.name), `${p.id}|${m.id}`);
      group ? group.append(option) : options.push(option);
    }
    if (group) options.push(group);
  }
  options.push(new Option(usable.length ? "添加或管理模型…" : "添加 API 模型…", MANAGE));
  $("#translator").replaceChildren(...options);
  $("#translator").value = translatorValue(settings);
  $("#translator").title = $("#translator").selectedOptions[0]?.text || "";
  $(".import-translator").hidden = false;
}

async function loadModels(settings) {
  const missing = usableProviders(settings).filter(p => !modelCache[p.id]);
  await Promise.all(missing.map(async p => {
    try {
      const { models } = await api("/api/settings/models", { method: "POST", body: { provider: p.id, baseUrl: p.baseUrl } });
      modelCache[p.id] = models;
    } catch { /* keep just the saved model */ }
  }));
  if (!missing.length) return;
  try { sessionStorage.setItem("translatorModels", JSON.stringify(modelCache)); } catch { /* ignore */ }
  if (!importing && document.activeElement !== $("#translator")) renderTranslator(translatorState);
}

async function loadTranslator() {
  let settings;
  try { settings = await api("/api/settings"); } catch { return; /* picker stays hidden */ }
  renderTranslator(settings);
  loadModels(settings);
}

$("#translator").addEventListener("change", async event => {
  const choice = event.target.value;
  if (choice === MANAGE) { location.href = "/settings/services#translation"; return; }
  const [provider, model] = choice.split("|");
  const body = choice === "local" ? { engine: "local" } : { engine: "api", provider, model };
  const label = event.target.selectedOptions[0].text;
  event.target.title = label;
  event.target.disabled = true;
  try {
    renderTranslator(await api("/api/settings", { method: "POST", body }));
    toast(choice === "local" ? "已切换为本地翻译" : `已切换为 ${label}`);
  } catch (error) {
    event.target.value = translatorValue(translatorState);
    event.target.title = event.target.selectedOptions[0]?.text || "";
    $("#formErr").textContent = error.message;
  } finally {
    event.target.disabled = importing;
  }
});
window.addEventListener("pageshow", event => { if (event.persisted) loadTranslator(); });
loadTranslator();
loadLibrary();
