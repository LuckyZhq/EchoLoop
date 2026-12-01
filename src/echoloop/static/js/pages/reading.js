import { waitForJob } from "/static/js/shared/jobs.js";

const CHAPTERS_PER_PAGE = 20;
let periodicals = { categories: [], periodicals: [] }, books = [], tab = null, topic = "", selectedBook = null;
let restoringList = true, listScrollTimer;
const chapterPages = new Map();
const textBox = $("#text");
function updateCount() {
  const words = (textBox.value.match(/[A-Za-z][A-Za-z'’-]*/g) || []).length;
  $("#count").textContent = words ? `${words} 词` : "";
}
textBox.addEventListener("input", updateCount);

function savedTab() { try { return localStorage.getItem("readingTab"); } catch { return null; } }
function saveTab(id) { try { localStorage.setItem("readingTab", id); } catch { /* private mode */ } }
function listState() {
  try { return JSON.parse(sessionStorage.getItem("readingListState") || "{}"); } catch { return {}; }
}
function saveListState() {
  if (restoringList) return;
  try { sessionStorage.setItem("readingListState", JSON.stringify({ tab, topic, scrollY: window.scrollY })); } catch {}
}
function syncTabUrl() {
  const url = new URL(location.href);
  url.searchParams.set("tab", tab === "classic" ? "classics" : tab);
  history.replaceState(history.state, "", url);
}
window.addEventListener("scroll", () => {
  clearTimeout(listScrollTimer);
  listScrollTimer = setTimeout(saveListState, 100);
}, { passive: true });
window.addEventListener("pagehide", saveListState);

function selectBook(id) {
  selectedBook = id;
  const url = new URL(location.href);
  if (id) url.searchParams.set("book", id); else url.searchParams.delete("book");
  history.replaceState(history.state, "", url);
}

function renderTabs() {
  const tabs = [["periodical", "外刊精读"], ["classic", "经典名著"], ["mine", "我的文章"]];
  if (!tabs.some(([id]) => id === tab)) tab = tabs[0][0];
  $("#tabs").innerHTML = tabs.map(([id, label]) =>
    `<button type="button" class="btn${id === tab ? " on" : ""}" role="tab" aria-selected="${id === tab}" aria-controls="${id === "periodical" ? "levelPanel" : id === "classic" ? "classicPanel" : "minePanel"}" tabindex="${id === tab ? 0 : -1}" data-tab="${esc(id)}">${esc(label)}</button>`).join("");
  $("#levelPanel").hidden = tab !== "periodical";
  $("#classicPanel").hidden = tab !== "classic";
  $("#minePanel").hidden = tab !== "mine";
  if (tab === "mine") loadList(); else if (tab === "periodical") renderLevel(); else renderBooks();
}

function renderLevel() {
  const all = periodicals.periodicals || [];
  const topics = (periodicals.categories && periodicals.categories.length)
    ? periodicals.categories
    : [...new Set(all.map(a => a.category || a.topic).filter(Boolean))];
  if (topic && !topics.includes(topic)) topic = "";
  const items = all.filter(a => !topic || (a.category || a.topic) === topic);
  $("#topics").innerHTML = [["", "全部"], ...topics.map(name => [name, name])].map(([value, label]) =>
    `<button type="button" class="topic-chip${topic === value ? " on" : ""}" aria-pressed="${topic === value}" data-topic="${esc(value)}">${esc(label)}</button>`).join("");
  $("#levelHint").textContent = `${topic || "全部"} · ${items.length} 篇`;
  $("#graded").innerHTML = items.length ? items.map(a => {
    const thumb = a.coverImageLocal || a.coverImageUrl || "";
    const cat = a.category || a.topic || "其他";
    const srcLabel = a.sourceName || a.cefr || a.levelLabel || a.level || "";
    const cached = Boolean(a.contentCached || a.articleId);
    const metaText = cached
      ? `${a.wordCount} 词 · ${a.readAt ? "读过" : "未读"}${a.publishedAt ? ` · ${a.publishedAt}` : ""}`
      : `未缓存 · 点击获取正文${a.publishedAt ? ` · ${a.publishedAt}` : ""}`;
    return `
    <article class="graded-card${a.articleId ? " opened" : ""}">
      <button type="button" class="graded-open" data-open="${esc(a.articleId || a.id)}">
        ${thumb ? `<span class="periodical-cover"><img src="${esc(thumb)}" alt="" loading="lazy" onerror="this.parentElement.remove()"></span>` : ""}
        <span class="graded-top"><span class="badge phrase">${esc(cat)}</span>${srcLabel ? `<span class="badge">${esc(srcLabel)}</span>` : ""}</span>
        <b>${esc(a.title)}</b>
        <span class="graded-meta">${esc(metaText)}</span>
      </button>
    </article>`;
  }).join("") : `<div class="empty">暂无外刊文章，可点击右上角「刷新外刊」同步最新内容。</div>`;
}

function bookCover(book, small = false) {
  const color = /^#[0-9a-f]{6}$/i.test(book.accentColor) ? book.accentColor : "#a7b6a6";
  return `<span class="book-cover${small ? " small" : ""}" style="--book-color:${color}">
    ${book.cover ? `<img src="${esc(book.cover)}" alt="">` : `<span class="book-cover-title">${esc(book.title)}</span><span class="book-cover-author">${esc(book.author)}</span>`}
  </span>`;
}

function chapterSection(ch) {
  return ch?.section || "body";
}

function visibleChapters(book) {
  return (Array.isArray(book?.chapters) ? book.chapters : []).filter(ch => chapterSection(ch) !== "hidden");
}

function bodyChaptersList(book) {
  return visibleChapters(book).filter(ch => chapterSection(ch) === "body");
}

function bookBodyStats(item) {
  if (Array.isArray(item?.chapters) && item.chapters.length) {
    const bodyList = bodyChaptersList(item);
    const completedSet = new Set(item.readingProgress?.completed_chapters || []);
    const completed = bodyList.filter(ch => ch.completedAt > 0 || completedSet.has(ch.chapterIndex)).length;
    return { total: bodyList.length, completed };
  }
  const total = item?.bodyChapters ?? item?.totalChapters ?? 0;
  const completed = item?.completedBodyChapters ?? item?.completedChapters ?? 0;
  return { total, completed: total > 0 ? Math.min(total, completed) : completed };
}

function isBookStarted(item) {
  const stats = bookBodyStats(item);
  return Boolean(
    item?.lastReadChapterId
    || stats.completed > 0
    || (item?.completedChapters || 0) > 0
    || (item?.readingProgress?.updated_at && Number(item?.readingProgress?.last_chapter_index) > 0)
  );
}

function formatChapterPageLabel(ch) {
  if (!ch?.pageStart) return "";
  const range = ch.pageEnd && ch.pageEnd !== ch.pageStart ? `${ch.pageStart}–${ch.pageEnd}` : ch.pageStart;
  return ch.pageSource === "estimated" ? `约 P.${range}` : `P.${range}`;
}

function resumeChapter(book) {
  const progress = book.readingProgress;
  const stats = bookBodyStats(book);
  if (progress?.updated_at && Number.isInteger(progress.last_chapter_index) && progress.last_chapter_index > 0) {
    if (stats.total > 0 && stats.completed >= stats.total) return null;
    if (!book.chapters) return book.resumeChapter || null;
    const vis = visibleChapters(book);
    const bodyList = bodyChaptersList(book);
    const completedSet = new Set(progress.completed_chapters || []);
    const isDone = ch => ch.completedAt > 0 || completedSet.has(ch.chapterIndex);
    const current = book.chapters.find(chapter => chapter.chapterIndex === progress.last_chapter_index);
    if (current && chapterSection(current) !== "hidden" && !isDone(current)) return current;
    const curPos = current ? book.chapters.indexOf(current) : -1;
    const after = curPos >= 0 ? book.chapters.slice(curPos + 1).find(ch => chapterSection(ch) !== "hidden" && !isDone(ch)) : null;
    return after || bodyList.find(ch => !isDone(ch)) || vis.find(ch => !isDone(ch)) || null;
  }
  if (!book.chapters) {
    return isBookStarted(book) ? (book.resumeChapter || null) : null;
  }
  const vis = visibleChapters(book);
  const bodyList = bodyChaptersList(book);
  if (!book.lastReadChapterId || (bodyList.length > 0 && bodyList.every(ch => ch.completedAt > 0))) return null;
  const index = book.chapters.findIndex(chapter => chapter.articleId === book.lastReadChapterId);
  if (index < 0) return null;
  const last = book.chapters[index];
  if (chapterSection(last) !== "hidden" && !(last.completedAt > 0)) return last;
  return book.chapters.slice(index + 1).find(ch => chapterSection(ch) !== "hidden" && !(ch.completedAt > 0))
    || bodyList.find(ch => !(ch.completedAt > 0))
    || vis.find(ch => !(ch.completedAt > 0))
    || null;
}

function bookRecentTs(book) {
  const updatedMs = book?.readingProgress?.updated_at ? Date.parse(book.readingProgress.updated_at) : 0;
  const serverMs = Number(book?.lastReadAt) ? Number(book.lastReadAt) * 1000 : 0;
  return Math.max(Number.isFinite(updatedMs) ? updatedMs : 0, Number.isFinite(serverMs) ? serverMs : 0);
}

function sortBooksByRecent(items) {
  return [...items].sort((a, b) => bookRecentTs(b) - bookRecentTs(a));
}

async function loadBookProgress(items) {
  await Promise.all(items.map(async item => {
    try {
      item.readingProgress = await api(`/api/classics/${encodeURIComponent(item.id)}/progress`);
      if (item.completedBodyChapters == null) {
        item.completedChapters = item.readingProgress.completed_chapters?.length ?? item.completedChapters;
      }
    } catch {}
  }));
  return sortBooksByRecent(items);
}

function formatBookLang(code) {
  const map = { en: "英文", fr: "法文", de: "德文", es: "西班牙文", it: "意大利文", ru: "俄文", ja: "日文", zh: "中文", la: "拉丁文", el: "希腊文", grc: "古希腊文", pt: "葡萄牙文", ar: "阿拉伯文" };
  const key = String(code || "").trim().toLowerCase();
  return key ? (map[key] || key.toUpperCase()) : "";
}

function bookMetaParts(item, includeAuthor = true) {
  const meta = item.metadata || {};
  const parts = [];
  if (includeAuthor && item.author) parts.push(item.author);
  if (meta.firstPublishedYear) parts.push(`${meta.firstPublishedYear}年首版`);
  if (meta.originalLanguage) parts.push(`原著 ${formatBookLang(meta.originalLanguage)}`);
  if (item.language) parts.push(`文本 ${formatBookLang(item.language)}`);
  if (meta.translator) parts.push(`译者 ${meta.translator}`);
  return parts;
}

function resumeChapterPage(book) {
  const resume = resumeChapter(book);
  const bodyList = bodyChaptersList(book);
  if (!resume || !bodyList.length) return 1;
  const idx = bodyList.findIndex(chapter => chapter.chapterIndex === resume.chapterIndex);
  return idx >= 0 ? Math.floor(idx / CHAPTERS_PER_PAGE) + 1 : 1;
}

function chapterPageItems(current, total) {
  const nums = new Set([1, total, current - 1, current, current + 1].filter(n => n >= 1 && n <= total));
  const sorted = [...nums].sort((a, b) => a - b);
  const items = [];
  for (let i = 0; i < sorted.length; i++) {
    if (i > 0) {
      const gap = sorted[i] - sorted[i - 1];
      if (gap === 2) items.push(sorted[i - 1] + 1);
      else if (gap > 2) items.push("...");
    }
    items.push(sorted[i]);
  }
  return items;
}

function resumeActionText(item, ch, allDone) {
  if (allDone) return "重新开始阅读";
  if (!ch || !isBookStarted(item)) return "开始阅读";
  const sec = chapterSection(ch);
  if (sec === "frontmatter") return "继续阅读前言";
  if (sec === "backmatter") return "继续阅读附录";
  const num = ch.bodyIndex || ch.chapterIndex;
  return (item.frontmatterChapters || 0) > 0 ? `继续阅读正文第 ${num} 章` : `继续阅读第 ${num} 章`;
}

function renderChapterRowHtml(book, chapter, showBodyIndex = false, fallbackPos = 0) {
  const pageLabel = formatChapterPageLabel(chapter);
  const title = chapter.displayTitle || chapter.title;
  const idxHtml = showBodyIndex
    ? `<span class="chapter-row-index">${String(chapter.bodyIndex || fallbackPos).padStart(2, "0")}</span>`
    : "";
  const subParts = [`${chapter.wordCount} 词`];
  if (pageLabel) subParts.push(`<span class="chapter-page-badge">${esc(pageLabel)}</span>`);
  return `
    <button type="button" class="chapter-row" data-chapter="${chapter.chapterIndex}" data-book-id="${esc(book.id)}">
      <span class="chapter-row-main">${idxHtml}<span><b>${esc(title)}</b><small>${subParts.join(" · ")}</small></span></span>
      <span class="${chapter.completedAt ? "chapter-done" : ""}">${chapter.completedAt ? "已读" : chapter.readAt ? "正在读" : "未读"} <span aria-hidden="true">→</span></span>
    </button>`;
}

function renderBooks() {
  const book = books.find(item => item.id === selectedBook);
  $("#bookshelf").hidden = !!book;
  $("#bookDetail").hidden = !book;
  if (!book) {
    $("#bookCount").textContent = `共 ${books.length} 本`;
    $("#bookList").innerHTML = books.length ? `<div class="bookshelf">${books.map(item => {
      const stats = bookBodyStats(item);
      const started = isBookStarted(item);
      const allDone = stats.total > 0 && stats.completed >= stats.total;
      const next = resumeChapter(item);
      const startTarget = next || item.resumeChapter || null;
      const cardMeta = bookMetaParts(item, false);
      const btnLabel = resumeActionText(item, next, allDone);
      const btnHtml = (started && next) || (!started && !allDone && startTarget)
        ? `<button type="button" class="book-resume" data-chapter="${(next || startTarget).chapterIndex}" data-book-id="${esc(item.id)}">${esc(btnLabel)}</button>`
        : `<button type="button" class="book-resume" data-book="${esc(item.id)}">${esc(btnLabel)}</button>`;
      return `<article class="classic-card">
        <button class="book-open" type="button" data-book="${esc(item.id)}">
          ${bookCover(item)}
          <span class="book-name">${esc(item.zhTitle || item.title)} ${item.zhTitle ? `<span>${esc(item.title)}</span>` : ""}</span>
          <span class="book-author">${esc(item.author)}</span>
          ${cardMeta.length ? `<span class="book-meta-line">${esc(cardMeta.join(" · "))}</span>` : ""}
          <span class="book-progress" role="progressbar" aria-label="${esc(item.zhTitle || item.title)}阅读进度" aria-valuemin="0" aria-valuemax="${stats.total}" aria-valuenow="${stats.completed}"><i style="width:${stats.total ? stats.completed / stats.total * 100 : 0}%"></i></span>
          <span class="book-progress-label">${started ? `已读 ${stats.completed} / ${stats.total} 章` : "未开始"}</span>
        </button>
        ${btnHtml}
        ${item.removable ? `<button type="button" class="del iconbtn" data-delete-book="${esc(item.id)}" aria-label="删除 ${esc(item.zhTitle || item.title)}">删除</button>` : ""}
      </article>`;
    }).join("")}</div>` : `<div class="empty">暂无经典名著。</div>`;
    return;
  }
  const vis = visibleChapters(book);
  const frontList = vis.filter(ch => chapterSection(ch) === "frontmatter");
  const bodyList = vis.filter(ch => chapterSection(ch) === "body");
  const backList = vis.filter(ch => chapterSection(ch) === "backmatter");
  const stats = bookBodyStats(book);
  const completed = stats.total > 0 && stats.completed >= stats.total;
  const resume = resumeChapter(book);
  const next = resume || bodyList[0] || vis[0];
  const detailMeta = bookMetaParts(book, true);
  const totalPages = Math.max(1, Math.ceil(bodyList.length / CHAPTERS_PER_PAGE));
  if (!chapterPages.has(book.id)) chapterPages.set(book.id, resumeChapterPage(book));
  const chapterPage = Math.max(1, Math.min(chapterPages.get(book.id), totalPages));
  chapterPages.set(book.id, chapterPage);
  const start = (chapterPage - 1) * CHAPTERS_PER_PAGE;
  const visibleBody = bodyList.slice(start, start + CHAPTERS_PER_PAGE);
  const resumePage = resume && chapterSection(resume) === "body" ? resumeChapterPage(book) : 1;
  const pagerHtml = bodyList.length > CHAPTERS_PER_PAGE ? `
    <nav class="chapter-pager" aria-label="章节目录分页">
      <button type="button" class="btn" data-chapter-page="${chapterPage - 1}" ${chapterPage <= 1 ? "disabled" : ""}>← 上一页</button>
      ${chapterPageItems(chapterPage, totalPages).map(item => item === "..."
        ? '<span class="chapter-pager-dots" aria-hidden="true">…</span>'
        : `<button type="button" class="btn${item === chapterPage ? " on" : ""}" data-chapter-page="${item}"${item === chapterPage ? ' aria-current="page"' : ""}>${item}</button>`
      ).join("")}
      <button type="button" class="btn" data-chapter-page="${chapterPage + 1}" ${chapterPage >= totalPages ? "disabled" : ""}>下一页 →</button>
      ${resume && chapterSection(resume) === "body" && resumePage !== chapterPage ? `<button type="button" class="btn chapter-pager-locate" data-chapter-page="${resumePage}">定位当前章</button>` : ""}
    </nav>` : "";

  const frontWords = frontList.reduce((sum, ch) => sum + (ch.wordCount || 0), 0);
  const frontOpen = resume && chapterSection(resume) === "frontmatter";
  const frontHtml = frontList.length ? `
    <details class="chapter-group-front"${frontOpen ? " open" : ""}>
      <summary>前言（${frontList.length} 节 · 共 ${frontWords.toLocaleString("zh-CN")} 词）</summary>
      <div class="chapter-list">${frontList.map(ch => renderChapterRowHtml(book, ch, false)).join("")}</div>
    </details>` : "";

  const backOpen = resume && chapterSection(resume) === "backmatter";
  const backHtml = backList.length ? `
    <details class="chapter-group-back"${backOpen ? " open" : ""}>
      <summary>附录与后记（${backList.length} 节）</summary>
      <div class="chapter-list">${backList.map(ch => renderChapterRowHtml(book, ch, false)).join("")}</div>
    </details>` : "";

  const primaryLabel = completed
    ? "重新开始阅读"
    : resume
      ? resumeActionText(book, resume, false)
      : "开始阅读";

  $("#bookDetail").innerHTML = `
    <button type="button" class="back-link book-back" data-bookshelf>← 返回书架</button>
    <div class="book-detail-head">
      ${bookCover(book, true)}
      <div class="book-detail-info">
        <h2>${esc(book.zhTitle || book.title)} ${book.zhTitle ? `<span>${esc(book.title)}</span>` : ""}</h2>
        <p class="book-author">${esc(detailMeta.join(" · ") || book.author)}</p>
        <p>${esc(book.description)}</p>
        <p class="muted">${book.sourceHash ? `正文 ${stats.total} 章${frontList.length ? ` · 前言 ${frontList.length} 节` : ""}${backList.length ? ` · 附录 ${backList.length} 节` : ""}` : `${stats.total} 章节选`} · ${book.wordCount} 词</p>
        <div class="book-detail-actions">
          ${next ? `<button type="button" class="btn primary" data-chapter="${next.chapterIndex}" data-book-id="${esc(book.id)}">${esc(primaryLabel)}</button>` : ""}
          ${book.sourceHash ? `<button type="button" class="btn" data-edit-structure="${esc(book.id)}">目录与页码</button>` : ""}
          ${book.sourceHash ? `<button type="button" class="btn" data-refresh-meta="${esc(book.id)}">更新元信息</button>` : ""}
          ${book.removable ? `<button type="button" class="btn" data-delete-book="${esc(book.id)}">删除本书</button>` : ""}
        </div>
      </div>
    </div>
    ${frontHtml}
    <div class="section-h" id="chapterDirectoryHead"><h2>正文目录</h2><span class="muted">已读 ${stats.completed} / ${stats.total} 章${frontList.length ? ` · 含 ${frontList.length} 节前言` : ""}</span></div>
    <div class="chapter-list">${visibleBody.map((ch, i) => renderChapterRowHtml(book, ch, true, start + i + 1)).join("")}</div>
    ${pagerHtml}
    ${backHtml}`;
}

function computeDraftPages(draft, bodyStartPage, wordsPerPage) {
  const startPage = Math.max(1, Number(bodyStartPage) || 1);
  const wpp = Math.max(50, Math.min(2000, Number(wordsPerPage) || 250));
  const bodyItems = draft.filter(ch => ch.section === "body");
  let bodyCounter = 0;
  for (const ch of draft) {
    ch._bodyIndex = ch.section === "body" ? ++bodyCounter : null;
    if (ch.section !== "body") {
      ch._estPage = ch.customPageStart.trim() || ch.epubPageStart || "";
    }
  }
  const posInt = s => (/^[1-9]\d*$/.test(String(s || "").trim()) ? Number(String(s).trim()) : null);
  const anchors = [];
  bodyItems.forEach((ch, idx) => {
    const n = posInt(ch.customPageStart);
    if (n !== null) anchors.push([idx, n]);
  });

  const preLimit = anchors.length ? anchors[0][0] : bodyItems.length;
  let cursor = startPage;
  for (let i = 0; i < preLimit; i++) {
    const ch = bodyItems[i];
    const custom = ch.customPageStart.trim();
    if (custom) { ch._estPage = custom; }
    else if (ch.epubPageStart) {
      ch._estPage = ch.epubPageStart;
      const numE = posInt(ch.epubPageEnd) || posInt(ch.epubPageStart);
      if (numE !== null) cursor = Math.max(cursor, numE + 1);
    } else {
      const len = Math.max(1, Math.round((ch.wordCount || 0) / wpp));
      ch._estPage = `约 ${cursor}`;
      cursor += len;
    }
  }
  for (let a = 0; a < anchors.length - 1; a++) {
    const [idxA, pageA] = anchors[a];
    const [idxB, pageB] = anchors[a + 1];
    const span = Math.max(0, pageB - pageA);
    const weights = bodyItems.slice(idxA, idxB).map(ch => Math.max(1, ch.wordCount || 0));
    const totalW = weights.reduce((s, w) => s + w, 0) || 1;
    let prevS = pageA;
    let cumW = weights[0];
    bodyItems[idxA]._estPage = String(pageA);
    for (let k = idxA + 1, off = 1; k < idxB; k++, off++) {
      const ch = bodyItems[k];
      if (!ch.customPageStart.trim()) {
        const est = Math.max(prevS, Math.min(pageB, pageA + Math.round(span * cumW / totalW)));
        ch._estPage = `约 ${est}`;
        prevS = est;
      } else {
        ch._estPage = ch.customPageStart.trim();
      }
      cumW += weights[off];
    }
  }
  if (anchors.length) {
    const [lastIdx, lastPage] = anchors[anchors.length - 1];
    let tailCursor = lastPage + Math.max(1, Math.round((bodyItems[lastIdx].wordCount || 0) / wpp));
    bodyItems[lastIdx]._estPage = String(lastPage);
    for (let i = lastIdx + 1; i < bodyItems.length; i++) {
      const ch = bodyItems[i];
      if (ch.customPageStart.trim()) { ch._estPage = ch.customPageStart.trim(); }
      else {
        const len = Math.max(1, Math.round((ch.wordCount || 0) / wpp));
        ch._estPage = `约 ${tailCursor}`;
        tailCursor += len;
      }
    }
  }
}

function openBookStructureEditor(book) {
  const struct = book.structure || {};
  let bodyStartPage = Number(struct.bodyStartPage) || 1;
  let wordsPerPage = Number(struct.wordsPerPage) || 250;
  let draft = (book.chapters || []).map(ch => ({
    chapterIndex: ch.chapterIndex,
    title: ch.title || "",
    customTitle: ch.customTitle || "",
    section: ch.section || "body",
    wordCount: ch.wordCount || 0,
    preview: ch.preview || "",
    epubPageStart: ch.epubPageStart || "",
    epubPageEnd: ch.epubPageEnd || "",
    customPageStart: ch.customPageStart || "",
  }));

  const dialog = document.createElement("dialog");
  dialog.className = "app-dialog book-structure-dialog";
  dialog.innerHTML = `
    <div class="book-meta-head">
      <div>
        <p class="app-dialog-msg">目录分区与页码配置</p>
        <p class="book-structure-hint">点击任意行的「设为正文第 1 章」可将其上方内容一键归入前言；页码留空将自动按前后锚点与词数推算。</p>
      </div>
      <button type="button" class="btn" data-close-structure>关闭</button>
    </div>
    <div class="book-structure-bar">
      <label class="book-structure-field">
        <span>正文第 1 章起始页码</span>
        <input type="number" min="1" step="1" id="structBodyStartPage" value="${bodyStartPage}">
      </label>
      <label class="book-structure-field">
        <span>估算密度（词/页）</span>
        <input type="number" min="50" max="2000" step="10" id="structWordsPerPage" value="${wordsPerPage}">
      </label>
      <button type="button" class="btn" id="structResetAuto">恢复自动识别</button>
    </div>
    <div class="book-structure-table-wrap">
      <table class="book-structure-table">
        <thead>
          <tr>
            <th>章节</th>
            <th>归属分区</th>
            <th>显示标题</th>
            <th>起始页码</th>
          </tr>
        </thead>
        <tbody id="structRows"></tbody>
      </table>
    </div>
    <div class="book-structure-foot">
      <span class="muted" id="structSummary"></span>
      <div class="book-structure-actions">
        <button type="button" class="btn" data-close-structure>取消</button>
        <button type="button" class="btn primary" id="structSave">保存配置</button>
      </div>
    </div>`;

  const tbody = $("#structRows", dialog);
  const summaryEl = $("#structSummary", dialog);
  const startPageInput = $("#structBodyStartPage", dialog);
  const wppInput = $("#structWordsPerPage", dialog);
  const saveBtn = $("#structSave", dialog);
  const resetBtn = $("#structResetAuto", dialog);

  function updateSummaryAndPlaceholders() {
    computeDraftPages(draft, bodyStartPage, wordsPerPage);
    const counts = { frontmatter: 0, body: 0, backmatter: 0, hidden: 0 };
    draft.forEach((ch, idx) => {
      counts[ch.section] = (counts[ch.section] || 0) + 1;
      const badge = tbody.querySelector(`[data-struct-badge="${idx}"]`);
      if (badge) {
        badge.textContent = ch.section === "body" ? `正文 ${ch._bodyIndex}` : ch.section === "frontmatter" ? "前言" : ch.section === "backmatter" ? "附录" : "隐藏";
        badge.className = `struct-sec-badge is-${ch.section}`;
      }
      const pageInput = tbody.querySelector(`[data-struct-page="${idx}"]`);
      if (pageInput) pageInput.placeholder = ch._estPage || "留空自动";
    });
    const parts = [`前言 ${counts.frontmatter} 节`, `正文 ${counts.body} 章`];
    if (counts.backmatter) parts.push(`附录 ${counts.backmatter} 节`);
    if (counts.hidden) parts.push(`隐藏 ${counts.hidden} 节`);
    summaryEl.textContent = parts.join(" · ");
  }

  function renderRows() {
    computeDraftPages(draft, bodyStartPage, wordsPerPage);
    tbody.innerHTML = draft.map((ch, idx) => {
      const roleBadge = ch.section === "body" ? `正文 ${ch._bodyIndex}` : ch.section === "frontmatter" ? "前言" : ch.section === "backmatter" ? "附录" : "隐藏";
      return `<tr class="struct-row is-${esc(ch.section)}">
        <td class="struct-col-info" title="${esc(ch.preview || ch.title)}">
          <div class="struct-ch-num">#${ch.chapterIndex} · ${ch.wordCount} 词</div>
          <span class="struct-sec-badge is-${esc(ch.section)}" data-struct-badge="${idx}">${roleBadge}</span>
        </td>
        <td class="struct-col-sec">
          <div class="struct-sec-controls">
            <select data-struct-sec="${idx}" aria-label="第 ${ch.chapterIndex} 章分区">
              <option value="frontmatter"${ch.section === "frontmatter" ? " selected" : ""}>前言</option>
              <option value="body"${ch.section === "body" ? " selected" : ""}>正文</option>
              <option value="backmatter"${ch.section === "backmatter" ? " selected" : ""}>附录</option>
              <option value="hidden"${ch.section === "hidden" ? " selected" : ""}>隐藏</option>
            </select>
            <button type="button" class="btn struct-set-start" data-set-body-start="${idx}">设为正文第 1 章</button>
          </div>
        </td>
        <td class="struct-col-title">
          <input type="text" data-struct-title="${idx}" value="${esc(ch.customTitle)}" placeholder="${esc(ch.title)}" aria-label="第 ${ch.chapterIndex} 章标题">
        </td>
        <td class="struct-col-page">
          <input type="text" inputmode="text" data-struct-page="${idx}" value="${esc(ch.customPageStart)}" placeholder="${esc(ch._estPage || "留空自动")}" aria-label="第 ${ch.chapterIndex} 章起始页码">
        </td>
      </tr>`;
    }).join("");
    updateSummaryAndPlaceholders();
  }

  renderRows();

  startPageInput.addEventListener("input", () => {
    const val = parseInt(startPageInput.value, 10);
    if (Number.isFinite(val) && val >= 1) {
      bodyStartPage = val;
      updateSummaryAndPlaceholders();
    }
  });
  wppInput.addEventListener("input", () => {
    const val = parseInt(wppInput.value, 10);
    if (Number.isFinite(val) && val >= 50 && val <= 2000) {
      wordsPerPage = val;
      updateSummaryAndPlaceholders();
    }
  });

  tbody.addEventListener("change", ev => {
    const sel = ev.target.closest("[data-struct-sec]");
    if (!sel) return;
    const idx = Number(sel.dataset.structSec);
    if (!draft[idx]) return;
    draft[idx].section = sel.value;
    renderRows();
  });

  tbody.addEventListener("input", ev => {
    const titleInp = ev.target.closest("[data-struct-title]");
    if (titleInp) {
      const idx = Number(titleInp.dataset.structTitle);
      if (draft[idx]) draft[idx].customTitle = titleInp.value;
      return;
    }
    const pageInp = ev.target.closest("[data-struct-page]");
    if (pageInp) {
      const idx = Number(pageInp.dataset.structPage);
      if (draft[idx]) {
        draft[idx].customPageStart = pageInp.value;
        updateSummaryAndPlaceholders();
      }
    }
  });

  dialog.addEventListener("click", async ev => {
    if (ev.target === dialog || ev.target.closest("[data-close-structure]")) {
      dialog.close();
      return;
    }
    const setStartBtn = ev.target.closest("[data-set-body-start]");
    if (setStartBtn) {
      const targetIdx = Number(setStartBtn.dataset.setBodyStart);
      if (Number.isInteger(targetIdx) && draft[targetIdx]) {
        draft.forEach((ch, idx) => {
          if (idx < targetIdx) {
            if (ch.section !== "hidden") ch.section = "frontmatter";
          } else if (idx === targetIdx) {
            ch.section = "body";
          } else if (ch.section === "frontmatter") {
            ch.section = "body";
          }
        });
        renderRows();
      }
      return;
    }
    if (ev.target === resetBtn && !resetBtn.disabled) {
      resetBtn.disabled = true;
      resetBtn.textContent = "恢复中…";
      try {
        const res = await api(`/api/classics/${encodeURIComponent(book.id)}/structure`, {
          method: "POST",
          body: { resetAuto: true },
        });
        Object.assign(book, {
          chapters: res.chapters,
          structure: res.structure,
          bodyChapters: res.bodyChapters,
          frontmatterChapters: res.frontmatterChapters,
          backmatterChapters: res.backmatterChapters,
          completedBodyChapters: res.completedBodyChapters,
        });
        bodyStartPage = Number(res.structure?.bodyStartPage) || 1;
        wordsPerPage = Number(res.structure?.wordsPerPage) || 250;
        startPageInput.value = String(bodyStartPage);
        wppInput.value = String(wordsPerPage);
        draft = res.chapters.map(ch => ({
          chapterIndex: ch.chapterIndex,
          title: ch.title || "",
          customTitle: ch.customTitle || "",
          section: ch.section || "body",
          wordCount: ch.wordCount || 0,
          preview: ch.preview || "",
          epubPageStart: ch.epubPageStart || "",
          epubPageEnd: ch.epubPageEnd || "",
          customPageStart: ch.customPageStart || "",
        }));
        renderRows();
        chapterPages.delete(book.id);
        renderBooks();
        toast("已恢复自动识别");
      } catch (err) {
        toast(err.message);
      } finally {
        resetBtn.disabled = false;
        resetBtn.textContent = "恢复自动识别";
      }
      return;
    }
    if (ev.target === saveBtn && !saveBtn.disabled) {
      const bsp = parseInt(startPageInput.value, 10);
      const wpp = parseInt(wppInput.value, 10);
      if (!Number.isInteger(bsp) || bsp < 1) {
        toast("正文第 1 章起始页码必须是大于 0 的整数。");
        return;
      }
      if (!Number.isInteger(wpp) || wpp < 50 || wpp > 2000) {
        toast("估算密度（词/页）需在 50 到 2000 之间。");
        return;
      }
      if (!draft.some(ch => ch.section === "body")) {
        toast("至少需要保留 1 个正文章节。");
        return;
      }
      saveBtn.disabled = true;
      saveBtn.textContent = "保存中…";
      try {
        const res = await api(`/api/classics/${encodeURIComponent(book.id)}/structure`, {
          method: "POST",
          body: {
            bodyStartPage: bsp,
            wordsPerPage: wpp,
            chapters: draft.map(ch => ({
              chapterIndex: ch.chapterIndex,
              section: ch.section,
              customTitle: ch.customTitle,
              customPageStart: ch.customPageStart,
            })),
          },
        });
        Object.assign(book, {
          chapters: res.chapters,
          structure: res.structure,
          bodyChapters: res.bodyChapters,
          frontmatterChapters: res.frontmatterChapters,
          backmatterChapters: res.backmatterChapters,
          completedBodyChapters: res.completedBodyChapters,
        });
        chapterPages.delete(book.id);
        dialog.close();
        renderBooks();
        toast("已保存目录与页码配置");
      } catch (err) {
        toast(err.message);
        saveBtn.disabled = false;
        saveBtn.textContent = "保存配置";
      }
    }
  });
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

function openBookMetaPicker(item, initialCandidates, initialQuery) {
  const providerNames = { open_library: "Open Library", google_books: "Google Books", gutendex: "Gutendex" };
  const dialog = document.createElement("dialog");
  dialog.className = "app-dialog book-meta-dialog";
  dialog.innerHTML = `
    <div class="book-meta-head">
      <p class="app-dialog-msg">选择匹配的书籍元信息</p>
      <button type="button" class="btn" data-close-meta>关闭</button>
    </div>
    <form class="book-meta-search">
      <input type="search" value="${esc(initialQuery)}" placeholder="输入英文书名重新搜索…" aria-label="按书名搜索">
      <button type="submit" class="btn primary">搜索</button>
    </form>
    <p class="muted book-meta-status"></p>
    <div class="book-meta-list"></div>`;
  const input = $(".book-meta-search input", dialog);
  const searchBtn = $(".book-meta-search button", dialog);
  const statusEl = $(".book-meta-status", dialog);
  const listEl = $(".book-meta-list", dialog);
  let current = Array.isArray(initialCandidates) ? initialCandidates : [];

  function renderList(emptyMsg) {
    statusEl.textContent = current.length ? `找到 ${current.length} 条候选记录，请选择最匹配的一本：` : emptyMsg;
    listEl.innerHTML = current.map((cand, idx) => {
      const parts = [
        cand.authors?.length ? cand.authors.join(", ") : "",
        cand.firstPublishedYear ? `${cand.firstPublishedYear}年首版` : (cand.editionDate ? `出版 ${cand.editionDate}` : ""),
        cand.publisher || "",
        cand.languages?.length ? cand.languages.map(formatBookLang).join("/") : "",
      ].filter(Boolean);
      return `<div class="book-meta-item">
        <div class="book-meta-info">
          <div class="book-meta-title">${esc(cand.title)} <span class="metadata-role-tag">${esc(providerNames[cand.provider] || cand.provider)}</span></div>
          ${parts.length ? `<div class="book-meta-sub">${esc(parts.join(" · "))}</div>` : ""}
        </div>
        <button type="button" class="btn" data-pick-cand="${idx}">选择</button>
      </div>`;
    }).join("");
  }

  renderList("按当前书名未查到匹配项，可修改英文书名后重试。");

  $(".book-meta-search", dialog).addEventListener("submit", async ev => {
    ev.preventDefault();
    const q = input.value.trim();
    if (!q || searchBtn.disabled) return;
    searchBtn.disabled = true;
    searchBtn.textContent = "搜索中…";
    try {
      const res = await api(`/api/classics/${encodeURIComponent(item.id)}/metadata/search`, { method: "POST", body: { query: q } });
      current = res.candidates || [];
      renderList(res.allFailed ? "外部元数据服务暂不可用，请检查网络或代理设置。" : "未找到匹配书目，可尝试精简或改用英文原名搜索。");
    } catch (err) {
      toast(err.message);
    } finally {
      searchBtn.disabled = false;
      searchBtn.textContent = "搜索";
    }
  });

  dialog.addEventListener("click", async ev => {
    if (ev.target === dialog || ev.target.closest("[data-close-meta]")) { dialog.close(); return; }
    const pick = ev.target.closest("[data-pick-cand]");
    if (!pick || pick.disabled) return;
    const cand = current[Number(pick.dataset.pickCand)];
    if (!cand) return;
    pick.disabled = true;
    pick.textContent = "应用中…";
    try {
      const res = await api(`/api/classics/${encodeURIComponent(item.id)}/metadata/apply`, { method: "POST", body: { candidate: cand } });
      if (res.author) item.author = res.author;
      item.metadata = res.metadata || item.metadata;
      if (res.description) item.description = res.description;
      dialog.close();
      renderBooks();
      toast(res.updatedFields?.length > 0 ? "已更新书籍元信息" : "所选书目暂无更多可补充字段");
    } catch (err) {
      toast(err.message);
      pick.disabled = false;
      pick.textContent = "选择";
    }
  });
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

async function openChapter(button) {
  if (button.disabled) return;
  const bookId = button.dataset.bookId, chapterIndex = Number(button.dataset.chapter);
  button.disabled = true;
  const box = $("#classicJob");
  box.hidden = false;
  box.textContent = "正在准备章节…";
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  try {
    const out = await api("/api/classics/open", { method: "POST", body: { bookId, chapterIndex } });
    const aid = out.articleId || await follow(out.job, box);
    location.href = `/reading/${encodeURIComponent(aid)}`;
  } catch (error) {
    box.hidden = false;
    box.textContent = error.message;
    button.disabled = false;
  }
}

// Show a job's progress in `box` until it finishes.
async function follow(job, box, fullJob = false) {
  box.hidden = false;
  const show = current => {
    const pct = fullJob ? Math.max(0, Math.min(100, Number(current.percent) || 0)) :
      current.stage === "annotate" ? 85 + current.percent * .15 : current.stage === "translate" ? 10 + current.percent * .75 : 5;
    box.innerHTML = `<b>${esc(current.stage === "translate" ? "翻译句子" : current.stageLabel)}</b> <span class="muted">${current.stage === "translate" || current.stage === "annotate" ? Math.round(current.percent) + "%" : ""}</span>
      <div class="recent-bar"><i style="width:${pct}%"></i></div>`;
  };
  show(job);
  job = await waitForJob(job.id, { onUpdate: show });
  return fullJob ? job : job.videoId;
}

async function refreshBooks() {
  const updated = await loadBookProgress(await api("/api/classics?summary=1"));
  while (selectedBook) {
    const active = updated.find(item => item.id === selectedBook);
    if (!active) { selectBook(null); break; }
    if (active.chapters) break;
    active.chapters = await api(`/api/classics/${encodeURIComponent(active.id)}/chapters`);
  }
  books = updated;
  renderBooks();
}

$("#importEpub").addEventListener("click", () => $("#epubInput").click());
$("#epubInput").addEventListener("change", async e => {
  const input = e.target, file = input.files[0], button = $("#importEpub"), box = $("#classicJob");
  if (!file) return;
  if (!/\.epub$/i.test(file.name) || !file.size || file.size > 50 * 1024 * 1024) {
    toast("请选择不超过 50 MB 的有效 EPUB 文件。");
    input.value = "";
    return;
  }
  button.disabled = true;
  try {
    let overwrite = false;
    while (true) {
      box.hidden = false;
      box.textContent = "正在上传 EPUB…";
      const response = await fetch(`/api/classics/import?filename=${encodeURIComponent(file.name)}${overwrite ? "&overwrite=1" : ""}`, {
        method: "POST", headers: { "Content-Type": "application/epub+zip" }, body: file,
      });
      const initial = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(initial.error || `请求失败 ${response.status}`);
      const job = await follow(initial, box, true);
      box.hidden = true;
      await refreshBooks();
      if (!job.skipped) { toast("导入完成"); break; }
      if (!(await confirmDialog("这本书已在书架中，要重新覆盖导入吗？", {
        detail: "将保留阅读进度和已翻译句子。", ok: "覆盖导入",
      }))) break;
      overwrite = true;
    }
  } catch (error) {
    box.hidden = false;
    box.textContent = error.message;
    toast(error.message);
  } finally {
    button.disabled = false;
    input.value = "";
  }
});

$("#refreshPeriodicals").addEventListener("click", async () => {
  const btn = $("#refreshPeriodicals");
  if (btn.disabled) return;
  btn.disabled = true;
  const prev = btn.textContent;
  btn.textContent = "正在刷新…";
  try {
    const res = await api("/api/periodicals/sync", { method: "POST", body: {} });
    periodicals = { ...periodicals, ...res };
    renderLevel();
    if (res.cooldown) {
      toast(`刷新过于频繁，请 ${res.waitSec} 秒后再试`);
    } else if (Array.isArray(res.errors) && res.errors.length) {
      const detail = res.errors.slice(0, 2).join("；") + (res.errors.length > 2 ? " 等" : "");
      toast(`同步完成：新增 ${res.added} 篇（${res.errors.length} 个来源获取失败：${detail}）`);
    } else {
      toast(`已同步 ${res.added} 篇新外刊（共 ${res.total} 篇）`);
    }
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
});

async function loadEngine() {
  try {
    const engine = await api("/api/settings");
    $("#engineHint").innerHTML = engine.engine === "api"
      ? `翻译：${esc(engine.model)} · <a href="/settings/services#translation">更换</a>`
      : `翻译：本地（离线） · <a href="/settings/services#translation">改用 API</a>`;
  } catch { /* hint stays empty */ }
}

async function loadList() {
  const items = (await api("/api/reading")).filter(a => a.section === "custom");
  $("#libCount").textContent = items.length ? `${items.length} 篇` : "";
  $("#list").innerHTML = items.length ? items.map(a => `
    <article class="article-item">
      <a class="article-link" href="/reading/${encodeURIComponent(a.id)}">
        <b>${esc(a.title)}${a.ai ? ` <span class="badge word">AI 写的</span>` : ""}</b>
        <span class="article-preview">${esc(a.preview)}</span>
        <span class="article-meta">${a.wordCount} 词 · ${a.sentenceCount} 句 · ${esc(translationLabel(a.translator, a.translatorModel, a.translator !== "local"))} · ${new Date(a.created * 1000).toLocaleDateString("zh-CN")}</span>
      </a>
      <button type="button" class="del iconbtn" data-id="${esc(a.id)}" aria-label="删除 ${esc(a.title)}">删除</button>
    </article>`).join("") : `<div class="empty">还没有自己的文章。粘贴一篇英文文章开始精读。</div>`;
}

document.addEventListener("click", async e => {
  const t = e.target.closest("[data-tab]");
  if (t) { selectBook(null); tab = t.dataset.tab; saveTab(tab); syncTabUrl(); renderTabs(); saveListState(); return; }
  const filter = e.target.closest("[data-topic]");
  if (filter) { topic = filter.dataset.topic; renderLevel(); saveListState(); return; }
  const deleteBook = e.target.closest("[data-delete-book]");
  if (deleteBook) {
    e.stopPropagation();
    const item = books.find(entry => entry.id === deleteBook.dataset.deleteBook);
    if (!item || !item.removable || deleteBook.disabled) return;
    deleteBook.disabled = true;
    try {
      if (!(await confirmDialog(`确定删除《${item.zhTitle || item.title}》吗？`, {
        detail: "将移除本书章节与阅读进度，已收藏的词句会保留。", ok: "删除", danger: true,
      }))) return;
      await api(`/api/classics/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      if (selectedBook === item.id) selectBook(null);
      await refreshBooks();
      toast("已删除");
    } catch (error) {
      toast(error.message);
    } finally {
      deleteBook.disabled = false;
    }
    return;
  }
  const refreshMeta = e.target.closest("[data-refresh-meta]");
  if (refreshMeta) {
    const item = books.find(entry => entry.id === refreshMeta.dataset.refreshMeta);
    if (!item || refreshMeta.disabled) return;
    refreshMeta.disabled = true;
    refreshMeta.textContent = "更新中…";
    try {
      const res = await api(`/api/classics/${encodeURIComponent(item.id)}/metadata/refresh`, { method: "POST", body: {} });
      if (res.author) item.author = res.author;
      item.metadata = res.metadata || item.metadata;
      if (res.description) item.description = res.description;
      renderBooks();
      if (res.updatedFields?.length > 0) toast("已更新书籍元信息");
      else if (res.status === "failed") toast("外部元数据服务暂不可用，请检查网络后重试");
      else openBookMetaPicker(item, res.candidates || [], item.title || "");
    } catch (error) {
      toast(error.message);
    } finally {
      if (refreshMeta.isConnected) {
        refreshMeta.disabled = false;
        refreshMeta.textContent = "更新元信息";
      }
    }
    return;
  }
  const editStructure = e.target.closest("[data-edit-structure]");
  if (editStructure) {
    const item = books.find(entry => entry.id === editStructure.dataset.editStructure);
    if (!item) return;
    if (!item.chapters) {
      try { item.chapters = await api(`/api/classics/${encodeURIComponent(item.id)}/chapters`); }
      catch (error) { toast(error.message); return; }
    }
    openBookStructureEditor(item);
    return;
  }
  const book = e.target.closest("[data-book]");
  if (book) {
    selectBook(book.dataset.book);
    const item = books.find(entry => entry.id === selectedBook);
    if (!item.chapters) {
      try { item.chapters = await api(`/api/classics/${encodeURIComponent(item.id)}/chapters`); }
      catch (error) { selectBook(null); toast(error.message); return; }
    }
    if (selectedBook === item.id) renderBooks();
    return;
  }
  if (e.target.closest("[data-bookshelf]")) { selectBook(null); renderBooks(); return; }
  const chapterPageBtn = e.target.closest("[data-chapter-page]");
  if (chapterPageBtn && !chapterPageBtn.disabled) {
    const item = books.find(entry => entry.id === selectedBook);
    if (item) {
      const totalPages = Math.max(1, Math.ceil(bodyChaptersList(item).length / CHAPTERS_PER_PAGE));
      const target = Math.max(1, Math.min(Number(chapterPageBtn.dataset.chapterPage) || 1, totalPages));
      chapterPages.set(item.id, target);
      renderBooks();
      $("#chapterDirectoryHead")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    return;
  }
  const chapter = e.target.closest("[data-chapter]");
  if (chapter) { openChapter(chapter); return; }
  const o = e.target.closest("[data-open]");
  if (o) { location.href = `/reading/${encodeURIComponent(o.dataset.open)}`; return; }
  const d = e.target.closest("[data-del], .del");
  if (d) {
    if (!(await confirmDialog("确定删除这篇文章吗？", { detail: "已收藏的词句会保留。", ok: "删除", danger: true }))) return;
    await api(`/api/reading/${encodeURIComponent(d.dataset.del || d.dataset.id)}`, { method: "DELETE" });
    loadList();
  }
});

$("#tabs").addEventListener("keydown", e => {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
  e.preventDefault();
  const buttons = [...$("#tabs").querySelectorAll("[data-tab]")];
  const index = buttons.findIndex(button => button.dataset.tab === tab);
  const next = e.key === "Home" ? 0 : e.key === "End" ? buttons.length - 1 :
    (index + (e.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length;
  selectBook(null);
  tab = buttons[next].dataset.tab;
  saveTab(tab);
  syncTabUrl();
  renderTabs();
  saveListState();
  $("#tabs").querySelector(`[data-tab="${tab}"]`).focus();
});

$("#form").addEventListener("submit", async e => {
  e.preventDefault();
  $("#formErr").textContent = "";
  const text = textBox.value.trim();
  if (!text) { $("#formErr").textContent = "请先粘贴英文文章。"; return; }
  $("#go").disabled = true;
  try {
    const job = await api("/api/reading", { method: "POST", body: { title: $("#title").value, text } });
    const aid = await follow(job, $("#job"));
    location.href = `/reading/${encodeURIComponent(aid)}`;
  } catch (error) {
    $("#job").hidden = true;
    $("#formErr").textContent = error.message;
    $("#go").disabled = false;
  }
});

(async () => {
  const state = listState();
  const params = new URLSearchParams(location.search);
  const saved = savedTab();
  const bookId = params.get("book");
  const requested = params.get("tab") === "classics" ? "classic" : params.get("tab");
  const initial = requested || state.tab || saved;
  tab = bookId ? "classic" : ["mine", "classic", "periodical"].includes(initial) ? initial : "periodical";
  topic = state.topic || "";
  selectedBook = bookId;
  await loadEngine();
  try {
    [periodicals, books] = await Promise.all([api("/api/periodicals"), api("/api/classics?summary=1")]);
    books = await loadBookProgress(books);
    const book = books.find(item => item.id === selectedBook);
    if (book && !book.chapters) book.chapters = await api(`/api/classics/${encodeURIComponent(book.id)}/chapters`);
  }
  catch (e) { toast(e.message); }
  renderTabs();
  syncTabUrl();
  requestAnimationFrame(() => {
    if (!bookId && Number.isFinite(state.scrollY)) window.scrollTo(0, state.scrollY);
    restoringList = false;
    saveListState();
  });
})();
