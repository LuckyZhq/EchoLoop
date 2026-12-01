const resultCache = new Map();
const pendingResults = new Map();
let pedagogyRequest = null;
let openPopover = null;
let popoverSequence = 0;
let savedPreferencesRequest = null;
const allowedPreferences = {
  csAccent: ["en-US", "en-GB"],
  csStyle: ["careful", "natural", "casual"],
  csDisplay: ["learner", "ipa"],
};

export function ensureConnectedSpeechPreferences() {
  try {
    if (Object.keys(allowedPreferences).every(name => localStorage.getItem(name) !== null)) return Promise.resolve();
  } catch { return Promise.resolve(); }
  if (!savedPreferencesRequest) {
    savedPreferencesRequest = fetch("/api/settings").then(response => response.ok ? response.json() : null).catch(() => null);
  }
  return savedPreferencesRequest.then(saved => {
    if (!saved) return;
    try {
      for (const [name, values] of Object.entries(allowedPreferences)) {
        if (localStorage.getItem(name) === null && values.includes(saved[name])) localStorage.setItem(name, saved[name]);
      }
    } catch { /* Storage may be unavailable; the default preferences still work. */ }
  });
}

function readOption(name, fallback) {
  try { return localStorage.getItem(name) || fallback; } catch { return fallback; }
}

function normalizedOptions(options = {}) {
  return {
    accent: options.accent || options.csAccent || readOption("csAccent", "en-US"),
    style: options.style || options.csStyle || readOption("csStyle", "natural"),
    display_mode: options.display_mode || options.displayMode || options.csDisplay || readOption("csDisplay", "learner"),
  };
}

function cacheKey(text, options) {
  return `${options.accent}:${options.style}:${options.display_mode}:${text}`;
}

export async function fetchConnectedSpeech(sentences, options = {}) {
  const texts = Array.isArray(sentences) ? sentences : [sentences];
  if (!texts.length) return [];
  if (texts.some(text => typeof text !== "string")) throw new TypeError("sentences must contain only text strings");
  const opts = normalizedOptions(options);
  const keys = texts.map(text => cacheKey(text, opts));
  const unique = new Map();
  texts.forEach((text, index) => { if (!resultCache.has(keys[index]) && !pendingResults.has(keys[index])) unique.set(keys[index], text); });

  const entries = [...unique.entries()];
  for (let offset = 0; offset < entries.length; offset += 100) {
    const batch = entries.slice(offset, offset + 100);
    const request = fetch("/api/connected-speech/annotate-batch", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ sentences: batch.map(([, text]) => text), ...opts }),
    }).then(async response => {
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || `语流音变请求失败 (${response.status})`);
      if (!Array.isArray(payload.results) || payload.results.length !== batch.length) throw new Error("语流音变响应格式无效");
      return payload.results;
    });
    batch.forEach(([key], index) => {
      const pending = request.then(results => {
        const result = results[index];
        if (pendingResults.get(key) === pending) {
          resultCache.set(key, result);
          pendingResults.delete(key);
        }
        return result;
      }, error => {
        if (pendingResults.get(key) === pending) pendingResults.delete(key);
        throw error;
      });
      pendingResults.set(key, pending);
    });
  }

  return Promise.all(keys.map(key => resultCache.has(key) ? resultCache.get(key) : pendingResults.get(key)));
}

export function fetchConnectedSpeechPedagogy() {
  if (!pedagogyRequest) {
    pedagogyRequest = fetch("/api/connected-speech/pedagogy").then(async response => {
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || "无法载入语流音变说明");
      return payload;
    }).catch(error => {
      pedagogyRequest = null;
      throw error;
    });
  }
  return pedagogyRequest;
}

function phoneClass(phone) {
  return phone.tag === "unreleased" ? "cs-phone cs-unreleased"
    : phone.tag === "elision" ? "cs-phone cs-elision"
      : phone.tag === "glide" ? "cs-phone cs-glide" : "cs-phone";
}

// The API uses Python code-point offsets; DOM ranges and cue selections use UTF-16.
function codePointOffsets(text) {
  const offsets = [0];
  for (const char of text) offsets.push(offsets[offsets.length - 1] + char.length);
  return offsets;
}

function markedTextSource(text, markedHtml) {
  const template = document.createElement("template");
  if (typeof markedHtml === "string") template.innerHTML = markedHtml;
  const root = template.content;
  const safe = [...root.querySelectorAll("*")].every(element =>
    ["SPAN", "MARK"].includes(element.tagName) &&
    [...element.attributes].every(attr => attr.name === "class" || attr.name === "title" || attr.name.startsWith("data-"))
  );
  if (!safe || root.textContent !== text) root.replaceChildren(document.createTextNode(text));

  const nodes = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node, offset = 0;
  while ((node = walker.nextNode())) {
    if (node.length) nodes.push({ node, start: offset, end: offset + node.length });
    offset += node.length;
  }
  return (start, end) => {
    const fragment = document.createDocumentFragment();
    if (end <= start) return fragment;
    const first = nodes.find(item => item.end > start);
    const last = nodes.find(item => item.start < end && item.end >= end);
    if (!first || !last) return fragment;
    const range = document.createRange();
    range.setStart(first.node, start - first.start);
    range.setEnd(last.node, end - last.start);
    let result = range.cloneContents();
    let parent = range.commonAncestorContainer;
    if (parent.nodeType === Node.TEXT_NODE) parent = parent.parentNode;
    while (parent && parent !== root) {
      const wrapper = parent.cloneNode(false);
      wrapper.append(result);
      result = wrapper;
      parent = parent.parentNode;
    }
    fragment.append(result);
    return fragment;
  };
}

function addWordText(wordElement, token, start, end, cloneText, links, options) {
  const charOffset = Number(options.charOffset) || 0;
  const word = token.word || "";
  const wordStart = Math.min(end, start + (token.leading_punct || "").length);
  const wordEnd = Math.max(wordStart, end - (token.trailing_punct || "").length);
  const offsets = codePointOffsets(word);
  const marks = Array.isArray(token.text_highlights) ? [...token.text_highlights] : [];
  marks.sort((a, b) => a.start - b.start || a.end - b.end);
  const cloneWithoutLookup = (from, to) => {
    const fragment = cloneText(from, to);
    for (const nested of fragment.querySelectorAll(".w")) {
      nested.classList.remove("w");
      nested.removeAttribute("data-w");
      nested.removeAttribute("data-k");
    }
    return fragment;
  };
  wordElement.append(cloneWithoutLookup(start, wordStart));
  let cursor = wordStart;
  const appendWordSlice = (from, to) => {
    if (to <= from) return;
    const slice = document.createElement("span");
    slice.className = "w";
    slice.dataset.w = word;
    slice.dataset.k = wordElement.dataset.k;
    slice.dataset.s = String(charOffset + from);
    slice.append(cloneWithoutLookup(from, to));
    if (options.keyboardLookup && !options.measure) {
      slice.setAttribute("role", "button");
      slice.setAttribute("aria-label", `查词：${word}`);
      slice.tabIndex = 0;
      slice.addEventListener("keydown", event => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        event.stopPropagation();
        (slice.querySelector("mark[data-key]") || slice).click();
      });
    }
    wordElement.append(slice);
  };
  for (const mark of marks) {
    if (mark.tag !== "unreleased" && mark.tag !== "elision") continue;
    const from = Math.max(cursor, Math.min(wordEnd, wordStart + (offsets[Number(mark.start)] ?? 0)));
    const to = Math.max(from, Math.min(wordEnd, wordStart + (offsets[Number(mark.end)] ?? 0)));
    appendWordSlice(cursor, from);
    if (to > from) {
      const span = document.createElement("span");
      span.className = mark.tag === "unreleased" ? "cs-unreleased" : "cs-elision";
      span.dataset.s = String(charOffset + from);
      span.append(cloneWithoutLookup(from, to));
      if (mark.tag === "unreleased" && !options.measure) {
        span.setAttribute("role", "button");
        span.tabIndex = 0;
        bindPopoverTrigger(span, token, links);
      }
      wordElement.append(span);
    }
    cursor = to;
  }
  appendWordSlice(cursor, wordEnd);
  wordElement.append(cloneWithoutLookup(wordEnd, end));
}

function karaokeIndex(text, start, end, fallback) {
  const matches = [...text.matchAll(/[A-Za-z][A-Za-z'’-]*/g)];
  const index = matches.findIndex(match => match.index < end && match.index + match[0].length > start);
  return index >= 0 ? index : fallback;
}

function bindPopoverTrigger(anchor, token, links) {
  anchor.setAttribute("aria-label", `查看“${token.word || "单词"}”的语流音变说明`);
  anchor.setAttribute("aria-expanded", "false");
  anchor.setAttribute("aria-haspopup", "dialog");
  const activate = async event => {
    event.stopPropagation();
    if (openPopover?.anchor === anchor) { closePopover(); return; }
    try {
      const map = await fetchConnectedSpeechPedagogy();
      if (anchor.isConnected) showPhenomenonPopover(anchor, token, links, map);
    } catch (error) {
      if (typeof toast === "function") toast(error.message);
    }
  };
  anchor.addEventListener("click", activate);
  anchor.addEventListener("keydown", event => {
    if (event.key === "Escape") return;
    event.stopPropagation();
    if (anchor.tagName !== "BUTTON" && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      activate(event);
    }
  });
}

function tokenHasLink(token, links) {
  const prefix = `p${token.idx}-`;
  return links.some(link => link.from_phone_id?.startsWith(prefix) || link.to_phone_id?.startsWith(prefix));
}

function createToken(token, text, start, end, links, cloneText, options) {
  const block = document.createElement("span");
  block.className = "cs-token";
  block.dataset.csToken = String(token.idx);

  const word = document.createElement("span");
  word.className = "cs-word";
  const wordStart = Math.min(end, start + (token.leading_punct || "").length);
  const wordEnd = Math.max(wordStart, end - (token.trailing_punct || "").length);
  word.dataset.k = String(karaokeIndex(text, wordStart, wordEnd, token.idx));
  const charOffset = Number(options.charOffset) || 0;
  word.dataset.s = String(charOffset + wordStart);
  addWordText(word, token, start, end, cloneText, links, options);
  block.append(word);

  const phenomena = Array.isArray(token.phenomena) ? token.phenomena : [];
  const interactive = phenomena.length > 0 || tokenHasLink(token, links);
  const ipa = document.createElement(interactive ? "button" : "span");
  ipa.className = `cs-ipa${interactive ? " cs-interactive" : ""}`;
  if (interactive) {
    ipa.type = "button";
    ipa.dataset.csToken = String(token.idx);
    if (!options.measure) bindPopoverTrigger(ipa, token, links);
  }
  let surfaceOffset = 0;
  const surface = token.surface || "";
  for (const phone of token.surface_phones || []) {
    if (phone.hidden) continue;
    const node = document.createElement("span");
    node.className = phoneClass(phone);
    node.dataset.phoneId = phone.id;
    const display = phone.display || phone.ipa || "";
    let stress = "";
    if (["'", ",", "ˈ", "ˌ"].includes(surface[surfaceOffset]) &&
        surface.slice(surfaceOffset + 1, surfaceOffset + 1 + display.length) === display) {
      stress = surface[surfaceOffset++];
    }
    if (surface.slice(surfaceOffset, surfaceOffset + display.length) === display) surfaceOffset += display.length;
    node.textContent = stress + display;
    ipa.append(node);
  }
  block.append(ipa);
  return block;
}

const mountedLines = new Map();
let removalObserver = null;

function trackMountedLine(line, cleanup) {
  mountedLines.set(line, cleanup);
  if (removalObserver) return;
  removalObserver = new MutationObserver(records => {
    if (!records.some(record => record.removedNodes.length)) return;
    for (const [tracked, release] of mountedLines) {
      if (!tracked.isConnected) {
        release();
        mountedLines.delete(tracked);
      }
    }
    if (!mountedLines.size) {
      removalObserver.disconnect();
      removalObserver = null;
    }
  });
  removalObserver.observe(document.documentElement, { childList: true, subtree: true });
}

export function renderConnectedSpeechLine(csData, cue = {}, options = {}) {
  const line = document.createElement("span");
  line.className = "cs-line";
  line.dataset.csSentence = String(options.sentenceId || 1);
  const text = typeof cue.text === "string" ? cue.text : (csData.text || "");
  const offsets = codePointOffsets(text);
  const cloneText = markedTextSource(text, options.markedHtml);
  const links = Array.isArray(csData.links) ? csData.links : [];
  let activeGroup = null, cursor = 0;
  for (const token of csData.tokens || []) {
    let start = offsets[token.char_start], end = offsets[token.char_end];
    if (start === undefined || end === undefined || start < cursor || end < start ||
        (typeof token.text === "string" && text.slice(start, end) !== token.text)) {
      if (!token.text) continue;
      start = text.indexOf(token.text, cursor);
      if (start < 0) continue;
      end = start + token.text.length;
    }
    const sameGroup = token.merge_group && activeGroup?.dataset.mergeGroup === String(token.merge_group);
    (sameGroup ? activeGroup : line).append(cloneText(cursor, start));
    const block = createToken(token, text, start, end, links, cloneText, options);
    if (token.merge_group) {
      if (!sameGroup) {
        activeGroup = document.createElement("span");
        activeGroup.className = "cs-merge-group";
        activeGroup.dataset.mergeGroup = String(token.merge_group);
        line.append(activeGroup);
      }
      activeGroup.append(block);
    } else {
      activeGroup = null;
      line.append(block);
    }
    cursor = end;
  }
  line.append(cloneText(cursor, text.length));
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("cs-arc-svg");
  svg.setAttribute("aria-hidden", "true");
  line.prepend(svg);
  if (options.measure) return line;

  const draw = () => requestAnimationFrame(() => {
    if (line.isConnected) drawLinkArcs(line, links);
  });
  // Detached pagination probes must never retain observers or global listeners.
  requestAnimationFrame(() => {
    if (!line.isConnected) return;
    let cleanup;
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(draw);
      observer.observe(line);
      cleanup = () => observer.disconnect();
    } else {
      window.addEventListener("resize", draw, { passive: true });
      cleanup = () => window.removeEventListener("resize", draw);
    }
    trackMountedLine(line, cleanup);
    if (document.fonts?.ready) document.fonts.ready.then(draw);
    draw();
  });
  return line;
}

export function drawLinkArcs(line, links = []) {
  const svg = line?.querySelector(".cs-arc-svg");
  if (!svg) return;
  const bounds = line.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  svg.setAttribute("viewBox", `0 0 ${bounds.width} ${bounds.height}`);
  svg.replaceChildren();
  const phones = new Map([...line.querySelectorAll("[data-phone-id]")].map(node => [node.dataset.phoneId, node]));
  for (const link of links) {
    const from = phones.get(link.from_phone_id), to = phones.get(link.to_phone_id);
    if (!from || !to) continue;
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
    let d;
    if (Math.abs(a.bottom - b.bottom) < 8) {
      const x1 = a.left + a.width / 2 - bounds.left;
      const x2 = b.left + b.width / 2 - bounds.left;
      const y1 = a.bottom - bounds.top + 1;
      const y2 = b.bottom - bounds.top + 1;
      d = `M ${x1} ${y1} Q ${(x1 + x2) / 2} ${Math.max(y1, y2) + 9} ${x2} ${y2}`;
    } else {
      const x = a.right - bounds.left - 1;
      const y = a.bottom - bounds.top;
      d = `M ${x} ${y} Q ${x + 4} ${y + 6} ${x + 8} ${y}`;
    }
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.classList.add("cs-arc-path");
    path.dataset.linkType = link.type || "linking";
    path.setAttribute("d", d);
    svg.append(path);
  }
}

function appendText(parent, tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text || "";
  parent.append(element);
  return element;
}

function closePopover() {
  if (!openPopover) return;
  const { element, anchor, abort } = openPopover;
  abort.abort();
  if (anchor.isConnected) {
    anchor.setAttribute("aria-expanded", "false");
    anchor.removeAttribute("aria-controls");
  }
  element.remove();
  openPopover = null;
}

export function closePhenomenonPopover() {
  closePopover();
}

export function showPhenomenonPopover(anchorEl, token, links = [], pedagogyMap = {}) {
  closePopover();
  const element = document.createElement("div");
  element.id = `cs-pop-${++popoverSequence}`;
  element.className = "pop cs-popover";
  element.setAttribute("role", "dialog");
  element.tabIndex = -1;
  element.setAttribute("aria-label", `“${token.word || "单词"}”的语流音变说明`);
  const abort = new AbortController();
  openPopover = { element, anchor: anchorEl, abort };
  anchorEl.setAttribute("aria-controls", element.id);
  anchorEl.setAttribute("aria-expanded", "true");

  const heading = appendText(element, "strong", "cs-popover-word", token.word || "");
  const canonical = appendText(element, "div", "cs-popover-pronunciation", `词典读音 /${token.dictionary || ""}/`);
  const actual = appendText(element, "div", "cs-popover-pronunciation", `语流读法 [${token.surface || ""}]`);
  heading.dataset.csWord = "";
  canonical.dataset.csCanonical = "";
  actual.dataset.csSurface = "";

  const related = links.filter(link => link.from_phone_id?.startsWith(`p${token.idx}-`) || link.to_phone_id?.startsWith(`p${token.idx}-`));
  const keys = new Set([...(token.phenomena || []), ...related.map(link => link.type)]);
  const notes = [...keys].map(key => [key, pedagogyMap[key]]).filter(([, item]) => item);
  if (!notes.length) appendText(element, "p", "cs-popover-tip", "这处音标参与了相邻词的语流连接。");
  for (const [key, item] of notes) {
    const row = document.createElement("section");
    row.className = "cs-popover-phenomenon";
    const title = document.createElement("div");
    title.className = "cs-popover-phenomenon-head";
    appendText(title, "strong", "cs-popover-label", item.label_zh || key);
    appendText(title, "span", `cs-practice cs-practice-${item.practice === "produce" ? "produce" : "understand"}`,
      item.practice === "produce" ? "建议模仿" : "只需听懂");
    appendText(title, "small", "cs-register", item.register || "");
    row.append(title);
    appendText(row, "p", "cs-popover-tip", item.tip_zh || "");
    const more = document.createElement("a");
    more.className = "cs-popover-more";
    more.href = `/knowledge?rule=${encodeURIComponent(key)}`;
    more.textContent = "查看规则详解 →";
    row.append(more);
    element.append(row);
  }
  document.body.append(element);
  const place = () => {
    const rect = anchorEl.getBoundingClientRect();
    const pop = element.getBoundingClientRect();
    if (!anchorEl.isConnected) { closePopover(); return; }
    const top = rect.bottom + pop.height + 8 <= innerHeight - 8
      ? rect.bottom + 8 : Math.max(8, Math.min(rect.top - pop.height - 8, innerHeight - pop.height - 8));
    const left = Math.max(8, Math.min(rect.left, innerWidth - pop.width - 8));
    element.style.top = `${top}px`;
    element.style.left = `${left}px`;
  };
  place();
  document.addEventListener("pointerdown", event => {
    if (!element.contains(event.target) && !anchorEl.contains(event.target)) closePopover();
  }, { capture: true, signal: abort.signal });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopImmediatePropagation();
      closePopover();
      if (anchorEl.isConnected) anchorEl.focus({ preventScroll: true });
    }
  }, { capture: true, signal: abort.signal });
  window.addEventListener("resize", place, { passive: true, signal: abort.signal });
  window.addEventListener("scroll", place, { passive: true, capture: true, signal: abort.signal });
  element.focus({ preventScroll: true });
  return element;
}
