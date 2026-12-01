const NAME = { en: "English", "zh-TW": "繁體中文" };
const ENGLISH = { en: "English definitions only", "zh-TW": "Traditional Chinese · Taiwan" };
const WEEKDAYS = ["一", "", "三", "", "五", "", "日"];
const HEATMAP_DAYS = 182;

let heatmapHistory = [];
let heatmapMetric = "all";

const tip = Object.assign(document.createElement("div"), { className: "viz-tip", hidden: true });
document.body.append(tip);

function showTip(clientX, clientY, html) {
  tip.innerHTML = html;
  tip.hidden = false;
  const x = Math.min(clientX + 14, innerWidth - tip.offsetWidth - 8);
  tip.style.left = `${Math.max(8, x)}px`;
  tip.style.top = `${Math.max(8, clientY - tip.offsetHeight - 12)}px`;
}

function hideTip() {
  tip.hidden = true;
}

function greetingText() {
  const h = new Date().getHours();
  if (h < 12) return "早安";
  if (h < 18) return "下午好";
  return "晚上好";
}

function parseIsoDate(iso) {
  const [y, m, d] = String(iso || "").split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

function isDayActive(d) {
  return (d.listenMin || 0) > 0 || (d.readMin || 0) > 0 || (d.dictate || 0) > 0 || (d.review || 0) > 0 || (d.new || 0) > 0;
}

function longestStreakIn(days) {
  let best = 0;
  let cur = 0;
  for (const d of days) {
    if (isDayActive(d)) {
      cur += 1;
      if (cur > best) best = cur;
    } else {
      cur = 0;
    }
  }
  return best;
}

function formatMinutes(val) {
  const num = Number(val) || 0;
  if (num > 0 && num < 1) return `${Math.round(num * 10) / 10}`;
  return `${Math.round(num)}`;
}

function renderHeader(plan, home, profile) {
  $("#dashGreeting").textContent = greetingText();
  const stageName = plan?.stage?.name || "基础";
  const reason = plan?.goal?.reason || {};
  const current = profile?.current ?? reason.current ?? null;
  const target = profile?.target ?? reason.target ?? null;
  const daysLeft = reason.daysLeft;

  const parts = [`阶段：${stageName}`];
  if (current !== null || target !== null) {
    parts.push(`${current ?? "未测"} 分 → 目标 ${target ?? "未设置"} 分`);
  } else {
    parts.push("设置水平与目标分数，生成每日计划");
  }
  if (daysLeft !== null && daysLeft !== undefined) {
    parts.push(daysLeft > 0 ? `距考试 ${daysLeft} 天` : "考试日已过");
  }
  $("#dashSub").textContent = parts.join(" · ");

  const pill = $("#dashGoalPill");
  if (daysLeft !== null && daysLeft !== undefined && daysLeft > 0) {
    pill.textContent = `距考试 ${daysLeft} 天`;
  } else if (target !== null) {
    pill.textContent = `目标 ${target} 分`;
  } else {
    pill.textContent = "设置目标";
  }

  const due = Number(home?.reviewDue || 0);
  const primary = $("#dashPrimaryAction");
  if (due > 0) {
    primary.href = "/review";
    primary.textContent = `复习 ${due} 个词 →`;
  } else {
    primary.href = "/listening";
    primary.textContent = "去视频精听 →";
  }
}

function renderKpis(plan, home, profile) {
  const days = plan?.history || [];
  const streak = Number(plan?.streak || 0);
  const longest = Math.max(streak, longestStreakIn(days));
  $("#kpiStreakVal").textContent = `${streak} 天`;
  $("#kpiStreakSub").textContent = longest > 0 ? `近半年最长 ${longest} 天` : "今天开始第 1 天";

  const today = days.length ? days[days.length - 1] : { listenMin: 0, readMin: 0 };
  const listenMin = Number(today.listenMin || 0);
  const readMin = Number(today.readMin || 0);
  $("#kpiTodayVal").textContent = `${formatMinutes(listenMin + readMin)} 分钟`;
  $("#kpiTodaySub").textContent = `精听 ${formatMinutes(listenMin)} 分钟 · 精读 ${formatMinutes(readMin)} 分钟`;

  const due = Number(home?.reviewDue || 0);
  $("#kpiReviewVal").textContent = `${due} 个`;
  $("#kpiReviewSub").textContent = due > 0 ? "点击进入今日复习 →" : "今天已经全部复习完";

  const vocabSize = profile?.vocabSize;
  const matureCount = Array.isArray(profile?.mature) ? profile.mature.length : 0;
  const learningCount = Number(home?.words || 0) + Number(home?.phrases || 0);
  if (vocabSize !== null && vocabSize !== undefined) {
    $("#kpiVocabLabel").textContent = "估算词汇量";
    $("#kpiVocabVal").textContent = `${vocabSize} 词`;
    $("#kpiVocabSub").textContent = `已记牢 ${matureCount} 个 · 在学 ${learningCount} 个`;
  } else {
    $("#kpiVocabLabel").textContent = "词汇积累";
    $("#kpiVocabVal").textContent = `${matureCount} 词`;
    $("#kpiVocabSub").textContent = `已记牢 ${matureCount} 个 · 在学 ${learningCount} 个`;
  }
}

function renderContinueVideo(video) {
  const slot = $("#continueVideo");
  if (!video) {
    slot.innerHTML = `
      <div class="continue-card continue-empty">
        <div class="continue-body">
          <span class="continue-kicker">视频精听</span>
          <h3 class="continue-title">还没有观看记录</h3>
          <p class="continue-desc">导入英文视频，自动生成双语字幕、词句精讲与逐句听写练习。</p>
          <a class="btn primary continue-cta" href="/listening">导入第一个视频 →</a>
        </div>
      </div>`;
    return;
  }
  const pct = Math.max(0, Math.min(100, Number(video.percent || 0)));
  const timeText = video.duration
    ? `${fmtTime(video.time)} / ${fmtTime(video.duration)}`
    : fmtTime(video.time);
  slot.innerHTML = `
    <a class="continue-card continue-video" href="${esc(video.href)}">
      <div class="continue-thumb">
        ${video.thumb
          ? `<img src="${esc(video.thumb)}" alt="" loading="lazy" onerror="this.remove()">`
          : `<span class="continue-thumb-empty" aria-hidden="true">▶</span>`}
        <span class="continue-badge">继续精听</span>
      </div>
      <div class="continue-body">
        <span class="continue-kicker">上次观看的视频</span>
        <h3 class="continue-title">${esc(video.title)}</h3>
        <div class="continue-meta">
          <span>看到 ${esc(timeText)}</span>
          <span>${pct}%</span>
        </div>
        <div class="continue-bar" aria-hidden="true"><i style="width:${pct}%"></i></div>
      </div>
    </a>`;
}

function renderContinueReading(item) {
  const slot = $("#continueReading");
  if (!item) {
    slot.innerHTML = `
      <div class="continue-card continue-empty">
        <div class="continue-body">
          <span class="continue-kicker">文章精读</span>
          <h3 class="continue-title">还没有阅读记录</h3>
          <p class="continue-desc">浏览每日外刊、导入 EPUB 原著或粘贴任意英文文章开始逐句精读。</p>
          <a class="btn primary continue-cta" href="/reading">浏览外刊与名著 →</a>
        </div>
      </div>`;
    return;
  }
  const pct = Math.max(0, Math.min(100, Number(item.percent || 0)));
  const color = /^#[0-9a-f]{6}$/i.test(item.accentColor) ? item.accentColor : "#a7b6a6";
  const coverHtml = item.cover
    ? `<div class="book-cover continue-book-cover" style="--book-color:${color}"><img src="${esc(item.cover)}" alt="" loading="lazy" onerror="this.remove()"></div>`
    : `<div class="book-cover continue-book-cover" style="--book-color:${color}">
         <span class="book-cover-title">${esc(item.title)}</span>
         <span class="book-cover-author">${esc(item.author || "")}</span>
       </div>`;

  const kicker = item.kind === "book" ? "继续阅读的名著" : "继续阅读的文章";
  const subParts = [];
  if (item.author) subParts.push(item.author);
  if (item.chapterTitle) subParts.push(item.chapterTitle);
  else if (item.kind === "article" && item.wordCount) subParts.push(`${item.wordCount} 词`);
  const progressText = item.kind === "book"
    ? `已读 ${item.completedChapters || 0} / ${item.totalChapters || 0} 章`
    : (item.completed ? "已读完" : "阅读中");

  slot.innerHTML = `
    <a class="continue-card continue-reading" href="${esc(item.href)}">
      ${coverHtml}
      <div class="continue-body">
        <span class="continue-kicker">${kicker}</span>
        <h3 class="continue-title">${esc(item.title)}</h3>
        ${subParts.length ? `<p class="continue-sub">${esc(subParts.join(" · "))}</p>` : ""}
        <div class="continue-meta">
          <span>${esc(progressText)}</span>
          <span>${pct}%</span>
        </div>
        <div class="continue-bar" aria-hidden="true"><i style="width:${pct}%"></i></div>
      </div>
    </a>`;
}

function metricValue(d, metric) {
  if (metric === "time") return (d.listenMin || 0) + (d.readMin || 0);
  if (metric === "words") return (d.review || 0) + (d.new || 0);
  return (d.listenMin || 0) + (d.readMin || 0) + (d.review || 0) * 0.5 + (d.new || 0) + (d.dictate || 0) * 1.5;
}

function renderHeatmap() {
  const board = $("#heatmapBoard");
  const days = heatmapHistory;
  if (!days.length) {
    board.innerHTML = "";
    $("#heatmapSummary").textContent = "暂无学习记录";
    return;
  }

  const activeDays = days.filter(isDayActive).length;
  const totalMin = Math.round(days.reduce((sum, d) => sum + (d.listenMin || 0) + (d.readMin || 0), 0));
  const totalWords = days.reduce((sum, d) => sum + (d.review || 0) + (d.new || 0), 0);
  const longest = longestStreakIn(days);
  $("#heatmapSummary").textContent = `近 26 周活跃 ${activeDays} 天 · 累计 ${totalMin} 分钟 · 词汇 ${totalWords} 次 · 最长连续 ${longest} 天`;

  const scores = days.map(d => metricValue(d, heatmapMetric));
  const positive = scores.filter(s => s > 0).sort((a, b) => a - b);
  const p90 = positive.length ? positive[Math.min(positive.length - 1, Math.floor(positive.length * 0.9))] : 1;
  const cap = Math.max(p90, heatmapMetric === "words" ? 8 : 12);
  const levelOf = v => {
    if (v <= 0) return 0;
    const ratio = v / cap;
    if (ratio <= 0.25) return 1;
    if (ratio <= 0.5) return 2;
    if (ratio <= 0.8) return 3;
    return 4;
  };

  const firstDow = (parseIsoDate(days[0].date).getDay() + 6) % 7;
  const cells = [
    ...Array.from({ length: firstDow }, () => null),
    ...days.map((d, idx) => ({ ...d, score: scores[idx], level: levelOf(scores[idx]) })),
  ];
  const weekCount = Math.ceil(cells.length / 7);
  while (cells.length < weekCount * 7) cells.push(null);

  const monthLabels = [];
  let lastMonth = -1;
  let lastCol = -10;
  for (let col = 0; col < weekCount; col++) {
    const colDays = cells.slice(col * 7, col * 7 + 7).filter(Boolean);
    if (!colDays.length) continue;
    const firstOfMonth = colDays.find(item => parseIsoDate(item.date).getDate() === 1);
    const pick = firstOfMonth || (col === 0 ? colDays[0] : null);
    if (!pick) continue;
    const month = parseIsoDate(pick.date).getMonth() + 1;
    if (month !== lastMonth) {
      if (col - lastCol < 2 && firstOfMonth && monthLabels.length) monthLabels.pop();
      if (col - lastCol >= 2 || firstOfMonth) {
        monthLabels.push({ col, label: `${month}月` });
        lastMonth = month;
        lastCol = col;
      }
    }
  }

  const colStyle = `grid-template-columns: repeat(${weekCount}, var(--hm-cell, 13px));`;
  const monthHtml = monthLabels.map(m => `<span style="grid-column:${m.col + 1}">${m.label}</span>`).join("");
  const weekHtml = WEEKDAYS.map(label => `<span>${label}</span>`).join("");
  const gridHtml = cells.map(cell => {
    if (!cell) return `<span class="hm-pad" aria-hidden="true"></span>`;
    const tipText = `<b>${esc(cell.date)}</b><br>精听 ${cell.listenMin} 分钟 · 精读 ${cell.readMin} 分钟<br>复习 ${cell.review} 次 · 新词 ${cell.new} 个 · 听写 ${cell.dictate} 句`;
    const aria = `${cell.date}：精听 ${cell.listenMin} 分钟，精读 ${cell.readMin} 分钟，复习 ${cell.review} 次，新词 ${cell.new} 个，听写 ${cell.dictate} 句`;
    return `<button type="button" class="hm-cell l${cell.level}" data-date="${esc(cell.date)}" data-tip="${esc(tipText)}" aria-label="${esc(aria)}"></button>`;
  }).join("");

  board.innerHTML = `
    <div class="heatmap-months" style="${colStyle}" aria-hidden="true">${monthHtml}</div>
    <div class="heatmap-days" aria-hidden="true">${weekHtml}</div>
    <div class="heatmap-grid" style="${colStyle}">${gridHtml}</div>`;
}

function renderPlanTasks(plan, profile) {
  const box = $("#dashPlanTasks");
  const hasGoal = profile?.current !== null && profile?.current !== undefined;
  let tasks = plan?.tasks || [];
  if (!hasGoal) {
    const days = plan?.history || [];
    const today = days.length ? days[days.length - 1] : { listenMin: 0, readMin: 0 };
    const listenDone = Math.round(today.listenMin || 0);
    const readDone = Math.round(today.readMin || 0);
    tasks = [
      { label: "精听视频", href: "/listening", unit: "分钟", done: listenDone, goal: 15, complete: listenDone >= 15 },
      { label: "精读文章", href: "/reading", unit: "分钟", done: readDone, goal: 10, complete: readDone >= 10 },
      { label: "完成 5 分钟水平测试", href: "/goals", unit: "项", done: 0, goal: 1, complete: false },
    ];
  }
  box.innerHTML = tasks.map(t => {
    const pct = t.goal === null
      ? (t.complete ? 100 : Math.round((t.done || 0) / Math.max(1, (t.done || 0) + (t.left || 0)) * 100))
      : Math.min(100, Math.round((t.done || 0) / Math.max(1, t.goal) * 100));
    const amount = t.goal === null
      ? (t.left ? `还剩 ${t.left} ${t.unit}` : "都复习完了")
      : `${t.done} / ${t.goal} ${t.unit}`;
    return `<a class="plan-task${t.complete ? " complete" : ""}" href="${esc(t.href)}">
      <span class="plan-check" aria-hidden="true">${t.complete ? "✓" : ""}</span>
      <span class="plan-label">${esc(t.label)}${t.note ? `<small>${esc(t.note)}</small>` : ""}</span>
      <span class="plan-bar" aria-hidden="true"><i style="width:${pct}%"></i></span>
      <span class="plan-amount">${esc(amount)}</span>
    </a>`;
  }).join("");
}

function renderShortcuts(home) {
  const mistakes = Number(home?.mistakes || 0);
  const vocabTotal = Number(home?.words || 0) + Number(home?.phrases || 0);
  const items = [
    { href: "/listening", title: "视频精听", desc: "导入视频 · 逐句听写", icon: "import" },
    { href: "/reading", title: "文章精读", desc: "外刊 · 原著 · 自定义", icon: "reading" },
    { href: "/mistakes", title: "错句本", desc: "听写错句集中重练", icon: "mistakes", badge: mistakes },
    { href: "/speaking", title: "口语练习", desc: "跟读评分 · 话题模考", icon: "speaking" },
    { href: "/writing", title: "写作与翻译", desc: "限时写作 · 逐句批改", icon: "writing" },
    { href: "/wordbook", title: "词书与生词", desc: vocabTotal ? `在学 ${vocabTotal} 个词条` : "选一本词书开始记", icon: "wordbook" },
  ];
  $("#dashShortcuts").innerHTML = items.map(item => `
    <a class="shortcut-item" href="${item.href}">
      <span class="nav-icon nav-${item.icon}" aria-hidden="true"></span>
      <span class="shortcut-text">
        <b>${item.title}${item.badge ? ` <span class="nav-badge">${item.badge > 99 ? "99+" : item.badge}</span>` : ""}</b>
        <small>${esc(item.desc)}</small>
      </span>
    </a>`).join("");
}

function setupFirstLanguageDialog(lang) {
  let localConfirmed = false;
  try { localConfirmed = localStorage.getItem("langConfirmed") === "1"; } catch {}
  if (localConfirmed || lang?.confirmed === true) return;

  const dialog = $("#firstLangDialog");
  if (!dialog) return;

  let selectedCode = lang.native || "zh-CN";
  let options = [];
  let active = -1;

  const label = code => ({
    code,
    name: NAME[code] || lang.nativeOptions?.[code] || code,
    english: ENGLISH[code] || (lang.englishNames?.[code] || "").replace(/\s*\(.*\)$/, ""),
  });

  const showSelected = () => {
    const item = label(selectedCode);
    $("#langName").textContent = item.name;
    $("#langEnglish").textContent = item.english;
    $("#langNote").textContent = storedLang(selectedCode) === "zh-CN"
      ? "离线词典、逐词释义和短语对照都可以用。"
      : selectedCode === "en"
        ? "不翻译字幕，只显示英文释义。"
        : "接上 API（设置 → API）就能看到母语的短语对照和单词释义；没有 API 时显示英文释义。";
  };

  const renderList = () => {
    const q = $("#langSearch").value.trim().toLowerCase();
    options = Object.keys(lang.nativeOptions || {}).map(label)
      .filter(l => !q || [l.code, l.name, l.english].some(x => x.toLowerCase().includes(q)));
    if (active >= options.length) active = options.length - 1;
    $("#langList").innerHTML = options.map((l, i) => `
      <li role="option" id="opt-${esc(l.code)}" data-code="${esc(l.code)}" aria-selected="${l.code === selectedCode}"
          class="${i === active ? "active" : ""}">
        <span class="lang-opt-name" ${(lang.rtl || []).includes(l.code) ? 'dir="rtl"' : ""}>${esc(l.name)}</span>
        <span class="lang-opt-english">${esc(l.english)}</span>
        <span class="lang-opt-check" aria-hidden="true"></span>
      </li>`).join("");
    $("#langEmpty").hidden = options.length > 0;
    $("#langSearch").setAttribute("aria-activedescendant", options[active] ? `opt-${options[active].code}` : "");
    $("#langList .active")?.scrollIntoView({ block: "nearest" });
  };

  const openPop = on => {
    $("#langPop").hidden = !on;
    $("#langButton").setAttribute("aria-expanded", String(on));
    if (on) {
      $("#langSearch").value = "";
      active = Math.max(0, Object.keys(lang.nativeOptions || {}).indexOf(selectedCode));
      renderList();
      $("#langSearch").focus();
    }
  };

  const pick = code => {
    selectedCode = code;
    openPop(false);
    showSelected();
  };

  const persistConfirmed = () => {
    try { localStorage.setItem("langConfirmed", "1"); } catch {}
  };

  $("#langButton").addEventListener("click", () => openPop($("#langPop").hidden));
  $("#langSearch").addEventListener("input", () => { active = 0; renderList(); });
  $("#langSearch").addEventListener("keydown", event => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      active = (active + (event.key === "ArrowDown" ? 1 : -1) + options.length) % Math.max(1, options.length);
      renderList();
    } else if (event.key === "Enter" && options[active]) {
      event.preventDefault();
      pick(options[active].code);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      openPop(false);
      $("#langButton").focus();
    }
  });
  $("#langList").addEventListener("click", event => {
    const li = event.target.closest("li[data-code]");
    if (li) pick(li.dataset.code);
  });
  $("#langList").addEventListener("mousemove", event => {
    const li = event.target.closest("li[data-code]");
    const i = li ? options.findIndex(o => o.code === li.dataset.code) : -1;
    if (i >= 0 && i !== active) {
      active = i;
      $$("#langList li").forEach((el, j) => el.classList.toggle("active", j === i));
    }
  });
  dialog.addEventListener("click", event => {
    if (!event.target.closest(".lang-field")) openPop(false);
  });

  $("#langKeepBtn").addEventListener("click", async () => {
    persistConfirmed();
    api("/api/language", { method: "POST", body: { native: lang.native, ui: lang.ui } }).catch(() => {});
    dialog.close();
  });

  $("#langConfirmBtn").addEventListener("click", async () => {
    persistConfirmed();
    const uiCode = lang.uiOptions && selectedCode in lang.uiOptions ? selectedCode : "en";
    if (selectedCode !== lang.native) {
      $("#langConfirmBtn").disabled = true;
      $("#langKeepBtn").disabled = true;
      try {
        await api("/api/language", { method: "POST", body: { native: selectedCode, ui: uiCode } });
        location.reload();
        return;
      } catch (error) {
        toast(error.message);
        $("#langConfirmBtn").disabled = false;
        $("#langKeepBtn").disabled = false;
        return;
      }
    }
    api("/api/language", { method: "POST", body: { native: lang.native, ui: lang.ui } }).catch(() => {});
    dialog.close();
  });

  showSelected();
  dialog.showModal();
}

$("#heatmapTabs").addEventListener("click", event => {
  const btn = event.target.closest("button[data-metric]");
  if (!btn || btn.dataset.metric === heatmapMetric) return;
  heatmapMetric = btn.dataset.metric;
  $$("#heatmapTabs button").forEach(b => {
    const on = b === btn;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", String(on));
  });
  renderHeatmap();
});

const board = $("#heatmapBoard");
board.addEventListener("pointermove", event => {
  const cell = event.target.closest(".hm-cell[data-tip]");
  if (cell) showTip(event.clientX, event.clientY, cell.dataset.tip);
  else hideTip();
});
board.addEventListener("pointerleave", hideTip);
board.addEventListener("focusin", event => {
  const cell = event.target.closest(".hm-cell[data-tip]");
  if (!cell) return;
  const r = cell.getBoundingClientRect();
  showTip(r.left, r.top, cell.dataset.tip);
});
board.addEventListener("focusout", hideTip);

async function init() {
  const [planRes, homeRes, recentRes, profileRes, langRes] = await Promise.allSettled([
    api(`/api/plan?days=${HEATMAP_DAYS}`),
    api("/api/home"),
    api("/api/home/recent"),
    api("/api/profile"),
    loadLanguage(),
  ]);

  const plan = planRes.status === "fulfilled" ? planRes.value : { streak: 0, history: [], tasks: [], stage: { name: "基础" }, goal: { reason: {} } };
  const home = homeRes.status === "fulfilled" ? homeRes.value : { reviewDue: 0, mistakes: 0, words: 0, phrases: 0 };
  const recent = recentRes.status === "fulfilled" ? recentRes.value : { video: null, reading: null };
  const profile = profileRes.status === "fulfilled" ? profileRes.value : {};
  const lang = langRes.status === "fulfilled" ? langRes.value : { confirmed: true, native: "zh-CN", nativeOptions: {} };

  heatmapHistory = Array.isArray(plan.history) ? plan.history : [];
  renderHeader(plan, home, profile);
  renderKpis(plan, home, profile);
  renderContinueVideo(recent?.video || null);
  renderContinueReading(recent?.reading || null);
  renderHeatmap();
  renderPlanTasks(plan, profile);
  renderShortcuts(home);
  setupFirstLanguageDialog(lang);
}

init();
