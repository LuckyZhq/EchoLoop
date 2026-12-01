const scopes = [
  ["all", "所有结果"], ["vocab", "生词"], ["sentence", "收藏句子"], ["video", "视频"], ["article", "文章"],
];
const vocabularyStatus = { learning: "学习中", known: "已掌握", unseen: "未开始" };
const historyKey = "searchHistory";
const dialog = document.createElement("dialog");
dialog.className = "search-dialog";
dialog.setAttribute("aria-label", "全局搜索");
dialog.innerHTML = `
  <div class="search-panel">
    <div class="search-head">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></svg>
      <input class="search-input" type="search" placeholder="搜索单词、句子、视频和文章" aria-label="全局搜索" role="combobox" aria-autocomplete="list" aria-controls="globalSearchResults" aria-expanded="false" autocomplete="off">
      <button class="search-close" type="button" aria-label="关闭搜索"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M5 5l14 14M19 5 5 19"/></svg></button>
    </div>
    <div class="search-filters" role="group" aria-label="搜索结果"></div>
    <div class="search-content">
      <p class="search-status" role="status" aria-live="polite"></p>
      <div class="search-results" id="globalSearchResults" role="listbox"></div>
      <div class="search-history" hidden>
        <div class="search-history-head"><span>最近搜索</span><button type="button" class="search-history-clear">清除搜索历史</button></div>
        <div class="search-history-list"></div>
      </div>
    </div>
  </div>`;
document.body.append(dialog);

const input = dialog.querySelector(".search-input");
const filters = dialog.querySelector(".search-filters");
const status = dialog.querySelector(".search-status");
const results = dialog.querySelector(".search-results");
const historyPanel = dialog.querySelector(".search-history");
const historyList = dialog.querySelector(".search-history-list");
let scope = "all", timer, controller, requestId = 0, active = -1, previousFocus;

for (const [value, label] of scopes) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "search-filter";
  button.dataset.scope = value;
  button.setAttribute("aria-pressed", String(value === scope));
  button.textContent = label;
  const count = document.createElement("span");
  count.className = "search-count";
  button.append(count);
  filters.append(button);
}

function readHistory() {
  try {
    const items = JSON.parse(localStorage.getItem(historyKey) || "[]");
    return Array.isArray(items) ? items.filter(item => typeof item === "string" && item.trim()).slice(0, 5) : [];
  } catch { return []; }
}

function saveHistory(query) {
  if (!query) return;
  try {
    const items = [query, ...readHistory().filter(item => item.toLowerCase() !== query.toLowerCase())].slice(0, 5);
    localStorage.setItem(historyKey, JSON.stringify(items));
  } catch {}
}

function showHistory() {
  const items = readHistory();
  historyList.replaceChildren();
  for (const query of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "search-history-item";
    button.textContent = query;
    button.addEventListener("click", () => {
      input.value = query;
      input.focus();
      queueSearch();
    });
    historyList.append(button);
  }
  historyPanel.hidden = !items.length;
}

function setActive(index) {
  const links = [...results.querySelectorAll(".search-result")];
  active = links.length ? Math.max(0, Math.min(index, links.length - 1)) : -1;
  links.forEach((link, position) => link.setAttribute("aria-selected", String(position === active)));
  if (active < 0) input.removeAttribute("aria-activedescendant");
  else {
    input.setAttribute("aria-activedescendant", links[active].id);
    links[active].scrollIntoView({ block: "nearest" });
  }
}

function highlight(element, value, query) {
  const text = String(value || "");
  const pattern = query.split(/\s+/).filter(Boolean).sort((left, right) => right.length - left.length)
    .map(term => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  let start = 0;
  for (const match of text.matchAll(new RegExp(pattern, "giu"))) {
    element.append(document.createTextNode(text.slice(start, match.index)));
    const mark = document.createElement("mark");
    mark.textContent = match[0];
    element.append(mark);
    start = match.index + match[0].length;
  }
  element.append(document.createTextNode(text.slice(start)));
}

function showResults(data, query) {
  const counts = data.counts || {};
  const totalCount = scopes.slice(1).reduce((sum, [name]) => sum + (Number(counts[name]) || 0), 0);
  for (const button of filters.children) {
    const count = button.querySelector(".search-count");
    count.textContent = String(button.dataset.scope === "all" ? totalCount : Number(counts[button.dataset.scope]) || 0);
  }
  results.replaceChildren();
  for (const item of Array.isArray(data.results) ? data.results : []) {
    if (!item || typeof item.href !== "string") continue;
    let url;
    try { url = new URL(item.href, location.href); } catch { continue; }
    if (url.origin !== location.origin || !["http:", "https:"].includes(url.protocol)) continue;
    const link = document.createElement("a");
    link.className = "search-result";
    link.id = `globalSearchResult${results.children.length}`;
    link.href = url.href;
    link.setAttribute("role", "option");
    link.setAttribute("aria-selected", "false");
    const vocabStatus = item.type === "vocab" ? vocabularyStatus[item.status] : "";
    for (const [className, value] of [
      ["search-result-title", item.title],
      [vocabStatus ? `status-badge ${item.status}` : "search-result-meta", vocabStatus || item.subtitle],
      ["search-result-text", item.text !== item.title ? item.text : ""],
      ["search-result-text", item.context !== item.text ? item.context : ""],
      ["search-result-zh", item.zh],
    ]) {
      if (!value) continue;
      const line = document.createElement("span");
      line.className = className;
      highlight(line, value, query);
      link.append(line);
    }
    link.addEventListener("click", event => {
      saveHistory(input.value.trim());
      dialog.close();
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (url.pathname !== location.pathname) return;
      if (url.pathname.startsWith("/player/") && url.searchParams.has("t")) {
        const time = Number(url.searchParams.get("t"));
        if (Number.isFinite(time) && time >= 0
            && !window.dispatchEvent(new CustomEvent("echoloop:search-seek", { detail: time, cancelable: true }))) {
          event.preventDefault();
          history.replaceState(history.state, "", url);
        }
      } else if (url.search === location.search && url.hash && url.hash === location.hash) {
        event.preventDefault();
        window.dispatchEvent(new Event("hashchange"));
      }
    });
    results.append(link);
  }
  active = -1;
  input.removeAttribute("aria-activedescendant");
  input.setAttribute("aria-expanded", String(results.children.length > 0));
  status.textContent = results.children.length ? `搜索结果 ${Number(data.total) || 0}` : "没有找到匹配结果";
}

function resetResults() {
  clearTimeout(timer);
  controller?.abort();
  requestId++;
  active = -1;
  results.replaceChildren();
  input.removeAttribute("aria-activedescendant");
  input.setAttribute("aria-expanded", "false");
  for (const count of filters.querySelectorAll(".search-count")) count.textContent = "";
}

async function search(query, id) {
  controller = new AbortController();
  const params = new URLSearchParams({ q: query, scope, limit: "30" });
  try {
    const response = await fetch(`/api/search?${params}`, { signal: controller.signal });
    if (!response.ok) throw new Error("Search failed");
    const data = await response.json();
    if (id === requestId && dialog.open) showResults(data, query);
  } catch (error) {
    if (id === requestId && error.name !== "AbortError" && dialog.open) status.textContent = "搜索失败，请重试";
  }
}

function queueSearch(delay = 200) {
  resetResults();
  const query = input.value.trim();
  if (!query) {
    status.textContent = "输入关键词开始搜索";
    showHistory();
    return;
  }
  historyPanel.hidden = true;
  status.textContent = "正在搜索…";
  timer = setTimeout(() => search(query, requestId), delay);
}

filters.addEventListener("click", event => {
  const button = event.target.closest(".search-filter");
  if (!button || button.dataset.scope === scope) return;
  scope = button.dataset.scope;
  for (const filter of filters.children) filter.setAttribute("aria-pressed", String(filter === button));
  input.focus();
  queueSearch(0);
});
input.addEventListener("input", () => queueSearch());
input.addEventListener("keydown", event => {
  if (event.isComposing) return;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    if (!results.children.length) return;
    event.preventDefault();
    setActive(active < 0 ? (event.key === "ArrowDown" ? 0 : results.children.length - 1)
      : active + (event.key === "ArrowDown" ? 1 : -1));
  } else if (event.key === "Enter") {
    event.preventDefault();
    const query = input.value.trim();
    saveHistory(query);
    const link = results.children[active < 0 ? 0 : active];
    if (link) link.click();
    else if (query) queueSearch(0);
  }
});
dialog.querySelector(".search-close").addEventListener("click", () => dialog.close());
dialog.querySelector(".search-history-clear").addEventListener("click", () => {
  try { localStorage.removeItem(historyKey); } catch {}
  showHistory();
});
dialog.addEventListener("click", event => {
  if (event.target !== dialog) return;
  const rect = dialog.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
});
dialog.addEventListener("close", () => {
  if (dialog.open) return;
  resetResults();
  if (previousFocus?.isConnected) previousFocus.focus();
});

export function openSearch() {
  if (dialog.open) { input.focus(); return; }
  previousFocus = document.activeElement;
  input.value = "";
  scope = "all";
  for (const filter of filters.children) filter.setAttribute("aria-pressed", String(filter.dataset.scope === scope));
  queueSearch();
  dialog.showModal();
  input.focus();
}

export function toggleSearch() {
  if (dialog.open) dialog.close();
  else openSearch();
}
