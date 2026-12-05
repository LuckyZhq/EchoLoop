import { useMemo, useState } from "react";
import type { MdxEntry, Note } from "./types";

type MdxMode = "bilingual" | "en";

const SHORT_NAMES: [RegExp, string][] = [
  [/朗文|LDOCE/i, "朗文 LDOCE"],
  [/牛津|OALD|Oxford/i, "牛津 OALD"],
  [/柯林斯|Collins/i, "柯林斯"],
  [/剑桥|CALD|Cambridge/i, "剑桥 CALD"],
  [/麦克米伦|Macmillan/i, "麦克米伦"],
  [/韦氏|Merriam/i, "韦氏词典"],
  [/美国传统|American Heritage/i, "美国传统"],
];

function shortDictName(name: string) {
  const raw = String(name || "").trim();
  if (!raw) return "本地词典";
  for (const [pattern, label] of SHORT_NAMES) if (pattern.test(raw)) return label;
  return raw.length > 12 ? `${raw.slice(0, 11)}…` : raw;
}

function normalizeHeadword(value: string) {
  return value.replace(/[¹²³⁴⁵⁶⁷⁸⁹⁰∙·•]/g, "").replace(/\s+/g, "").toLowerCase();
}

function normalizeIpa(value: string) {
  return value.replace(/[/[\]\sˈˌ:ː]/g, "")
    .replaceAll("ә", "ə").replaceAll("ɚ", "ə").replaceAll("ɝ", "ɜ")
    .replaceAll("ɛ", "e").replaceAll("i", "ɪ").replaceAll("u", "ʊ")
    .replaceAll("g", "ɡ").toLowerCase();
}

function equivalentPhonetic(outer: string, mdx: string) {
  const target = normalizeIpa(outer);
  if (!target || !mdx) return false;
  return mdx.split(/[;,]/).some(part => {
    const value = normalizeIpa(part);
    return value && value === target;
  });
}

function estimateHeight(html: string, mode: MdxMode, hideHead: boolean, hidePhonetic: boolean) {
  let probe = String(html || "");
  if (hideHead && hidePhonetic) {
    probe = probe.replace(/<div[^>]*class="[^"]*ldoce-head-primary[^"]*"[^>]*>[\s\S]*?<\/div>/gi, "");
  }
  let closedFolds = 0;
  probe = probe.replace(/<details\b(?![^>]*\bopen\b)[^>]*>([\s\S]*?)<\/details>/gi, (_all, inner) => {
    closedFolds++;
    const summary = /<summary\b[^>]*>([\s\S]*?)<\/summary>/i.exec(inner);
    return summary ? `<summary>${summary[1]}</summary>` : "";
  });
  if (mode === "en") {
    probe = probe.replace(/<([a-z]+)[^>]*data-mdx-cn="1"[^>]*>[\s\S]*?<\/\1>/gi, "");
  } else {
    probe = probe.replace(/<([a-z]+)[^>]*data-mdx-en="1"[^>]*>[\s\S]*?<\/\1>/gi, "");
  }
  probe = probe.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  const textLength = probe.length;
  const count = (pattern: RegExp) => (probe.match(pattern) || []).length;
  const senses = count(/class="ldoce-sense"/g);
  const auxRows = count(/class="ldoce-sense-aux"/g);
  const items = count(/class="ldoce-(?:pattern|example)-item"/g);
  const defs = count(/class="ldoce-(?:def|cn-def|subsense|gram-cue|xref|note|pos-row)"/g);
  const standaloneFolds = Math.max(0, closedFolds - auxRows * 2);
  const genericBlocks = count(/<(?:br|p|div|li|tr|hr)\b/gi);
  const lines = Math.max(1, Math.ceil(textLength / 46));
  const extra = senses
    ? senses * 0.75 + items * 0.45 + defs * 0.3 + auxRows * 0.65 + standaloneFolds * 0.55
    : genericBlocks * 0.65;
  const raw = 24 + (lines + extra) * 22;
  return Math.max(96, Math.min(Math.max(180, Math.min(460, innerHeight - 230)), raw));
}

function frameDocument(entry: MdxEntry, note: Note, mode: MdxMode, dark: boolean) {
  const head = /data-mdx-headword="([^"]*)"/.exec(entry.html || "")?.[1] || "";
  const phon = /data-mdx-phonetic="([^"]*)"/.exec(entry.html || "")?.[1] || "";
  const base = note.en;
  const hideHead = Boolean(head && base && normalizeHeadword(head) === normalizeHeadword(base));
  const hidePhonetic = Boolean(hideHead && note.phonetic && equivalentPhonetic(note.phonetic, phon));
  const html = `<!doctype html><html><head><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:;">
    <style>${frameCss(dark)}</style></head>
    <body data-mdx-mode="${mode}" data-hide-head="${hideHead ? "1" : "0"}" data-hide-phonetic="${hidePhonetic ? "1" : "0"}">${entry.html}</body></html>`;
  return { html, height: estimateHeight(entry.html, mode, hideHead, hidePhonetic) };
}

interface ThemeColors { paper: string; ink: string; muted: string; border: string; accent: string }

function themeColors(dark: boolean): ThemeColors {
  if (dark) return { paper: "#302f29", ink: "#ece6da", muted: "#a8a093", border: "#56514a", accent: "#8fb4f5" };
  const style = getComputedStyle(document.documentElement);
  const read = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    paper: read("--ll-paper", "#fbf7ec"),
    ink: read("--ll-ink", "#2f2b23"),
    muted: read("--ll-ink-muted", "#7d7768"),
    border: read("--ll-pencil-mark", "#cfc6b4"),
    accent: read("--ll-focus", "#3b6ea5"),
  };
}

function frameCss(dark: boolean) {
  const colors = themeColors(dark);
  const background = colors.paper;
  const foreground = colors.ink;
  const muted = colors.muted;
  const border = colors.border;
  const accent = colors.accent;
  return `
    :root {
      color-scheme: ${dark ? "dark" : "light"};
      --mdx-bg: ${background};
      --mdx-fg: ${foreground};
      --mdx-secondary: color-mix(in srgb, ${foreground} 78%, ${muted});
      --mdx-muted: ${muted};
      --mdx-border: ${border};
      --mdx-accent: ${accent};
      --mdx-font: Georgia, "Times New Roman", "Noto Serif CJK SC", serif;
    }
    html, body {
      margin: 0; padding: 4px 2px 6px 0;
      font-family: var(--mdx-font); font-size: 15px; font-weight: 400; line-height: 1.65;
      color: var(--mdx-fg); background: var(--mdx-bg);
      overflow-x: hidden; overflow-y: auto; overflow-wrap: anywhere;
      scrollbar-width: thin; scrollbar-color: var(--mdx-border) transparent;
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
  `;
}

export function MdxPanel({ entries, note }: { entries: MdxEntry[]; note: Note }) {
  const [active, setActive] = useState(0);
  const [mode, setMode] = useState<MdxMode>(() => {
    try { return localStorage.getItem("mdxLangMode") === "en" ? "en" : "bilingual"; } catch { return "bilingual"; }
  });
  const dark = document.documentElement.dataset.echoTheme === "dark";
  const groups = useMemo(() => {
    const map = new Map<string, { key: string; name: string; entries: MdxEntry[] }>();
    for (const entry of entries) {
      const key = entry.dictionaryId || entry.dictionaryName || "dict";
      const group = map.get(key) || { key, name: entry.dictionaryName || "本地词典", entries: [] };
      group.entries.push(entry);
      map.set(key, group);
    }
    return [...map.entries()];
  }, [entries]);
  const multiple = groups.length > 1;
  const current = groups[Math.min(active, groups.length - 1)]?.[1];
  const currentEntries = current?.entries || [];
  const hasChinese = entries.some(entry => /data-mdx-cn="1"/.test(entry.html || ""));
  const baseLower = (note.en || "").toLowerCase();

  if (!entries.length) return <p className="mdx-empty">本地词典未收录该词条</p>;
  const frames = currentEntries.map((entry, index) => {
    const hit = entry.keyText || "";
    const frame = frameDocument(entry, note, mode, dark);
    const showMeta = multiple || (currentEntries.length > 1 && Boolean(hit) && Boolean(baseLower) && hit.toLowerCase() !== baseLower);
    return <div className="mdx-entry" key={index}>
      {showMeta && <div className="mdx-entry-meta">
        <span className="mdx-dict-name" title={entry.dictionaryName || current?.name}>
          {shortDictName(entry.dictionaryName || current?.name || "")}
        </span>
        {hit && (!baseLower || hit.toLowerCase() !== baseLower) && <span className="mdx-headword-badge">词条：{hit}</span>}
      </div>}
      <iframe
        className="mdx-frame"
        title={entry.dictionaryName || "本地词典"}
        sandbox=""
        referrerPolicy="no-referrer"
        srcDoc={frame.html}
        style={{ height: `${frame.height}px` }}
      />
    </div>;
  });

  return <div className="mdx-panel-body">
    <div className="mdx-tools" data-mdx-tools>
      {!multiple && current && <>
        {(() => {
          const hit = (current.entries[0]?.keyText || "").trim();
          return hit && (!baseLower || hit.toLowerCase() !== baseLower)
            ? <span className="mdx-headword-badge">词条：{hit}</span>
            : null;
        })()}
        <span className="mdx-dict-name" title={current.name}>{shortDictName(current.name)}</span>
      </>}
      {hasChinese && <div className="mdx-lang-switch" role="group" aria-label="释义语言">
        {(["en", "bilingual"] as MdxMode[]).map(value => <button
          key={value}
          type="button"
          className={`mdx-lang-btn${mode === value ? " is-active" : ""}`}
          aria-pressed={mode === value}
          onClick={() => {
            setMode(value);
            try { localStorage.setItem("mdxLangMode", value); } catch { /* storage may be unavailable */ }
          }}
        >{value === "en" ? "英英" : "双解"}</button>)}
      </div>}
    </div>
    {multiple && <div className="mdx-tabs" role="tablist" aria-label="本地词典">
      {groups.map(([key, group], index) => <button
        key={key || index}
        type="button"
        role="tab"
        title={group.name}
        aria-selected={index === active}
        className={`mdx-tab${index === active ? " is-active" : ""}`}
        onClick={() => setActive(index)}
      >{shortDictName(group.name)}</button>)}
    </div>}
    <div className="mdx-entries" data-mdx-entries>{frames}</div>
  </div>;
}
