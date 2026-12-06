import { useId, useLayoutEffect, useRef, useState, type HTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api } from "@/lib/api";

export interface Category { id: string; title_zh: string; title_en: string }
export interface Example { text: string; zh: string; note?: string }
export interface Rule {
  id: string;
  category: string;
  title_zh: string;
  title_en: string;
  summary_zh: string;
  practice: "produce" | "understand";
  register: string;
  accent_note: string;
  preview_text: string;
  preview_ipa: string;
  strategy_zh: string;
  triggers: string[];
  exceptions: string[];
  articulation_zh: string;
  listening_zh: string;
  demo_accent: string;
  demo_style: string;
  examples: Example[];
}
export interface WeakForm { word: string; pos_zh: string; weak_ipa: string; strong_ipa: string; weak_example: string; weak_example_zh: string; strong_example: string; strong_example_zh: string }
export interface Contraction { full: string; reduced: string; ipa: string; practice: string; register: string; example: string; example_zh: string; blocker: string }
export interface IpaSymbol { symbol: string; learner: string; name_zh: string; cue_zh: string; example_word: string; example_ipa: string; rule_id: string }
export interface Payload {
  categories: Category[];
  rules: Rule[];
  aliases: Record<string, string>;
  cheatsheets: { weak_forms: WeakForm[]; contractions: Contraction[]; ipa_symbols: IpaSymbol[] };
  sandbox_presets: string[];
}
export interface CSToken {
  text: string;
  word: string;
  idx: number;
  leading_punct?: string;
  trailing_punct?: string;
  char_start: number;
  char_end: number;
  ipa: string;
  surface: string;
  surface_phones?: Phone[];
  text_highlights?: TextHighlight[];
  phenomena?: string[];
  merge_group?: string | number | null;
}
interface Phone { id?: string; ipa?: string; display?: string; tag?: string; hidden?: boolean }
interface TextHighlight { start: number; end: number; tag: string }
interface CSLink { type: string; from_word: string; to_word: string; from_phone_id?: string; to_phone_id?: string }
export interface CSData { text: string; tokens: CSToken[]; links?: CSLink[] }
export interface PedagogyNote { label_zh: string; practice: string; register: string; tip_zh: string }

export function resolvedRule(payload: Payload, key: string | undefined) {
  if (!key) return null;
  const id = payload.aliases[key] || key;
  return payload.rules.find(rule => rule.id === id) || null;
}

let pedagogyCache: Record<string, PedagogyNote> | null = null;
let pedagogyRequest: Promise<Record<string, PedagogyNote>> | null = null;

function loadPedagogy() {
  if (pedagogyCache) return Promise.resolve(pedagogyCache);
  if (!pedagogyRequest) {
    pedagogyRequest = api<Record<string, PedagogyNote>>("/api/connected-speech/pedagogy")
      .then(notes => { pedagogyCache = notes; return notes; })
      .catch(reason => { pedagogyRequest = null; throw reason; });
  }
  return pedagogyRequest;
}

function phoneClass(phone: Phone) {
  if (phone.tag === "unreleased") return "cs-phone cs-unreleased";
  if (phone.tag === "elision") return "cs-phone cs-elision";
  if (phone.tag === "glide") return "cs-phone cs-glide";
  return "cs-phone";
}

function PhenomenonPopover({ state, payload, onClose, onRule }: {
  state: { token: CSToken; anchor: HTMLElement; notes: Record<string, PedagogyNote> };
  payload: Payload;
  onClose: () => void;
  onRule: (rule: Rule) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const popoverId = useId();
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);

  useLayoutEffect(() => {
    const place = () => {
      const element = box.current;
      const anchor = state.anchor;
      if (!element) return;
      if (!anchor.isConnected) { onClose(); return; }
      const rect = anchor.getBoundingClientRect();
      const width = element.offsetWidth;
      const height = element.offsetHeight;
      const margin = 8;
      const left = Math.min(Math.max(margin, rect.left), window.innerWidth - width - margin);
      let top = rect.bottom + 8;
      if (top + height > window.innerHeight - margin) top = Math.max(margin, rect.top - height - 8);
      setPosition({ top, left });
    };
    place();
    const closeOnPointer = (event: PointerEvent) => {
      const target = event.target as Node;
      if (box.current?.contains(target) || state.anchor.contains(target)) return;
      onClose();
    };
    const closeOnKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      onClose();
      if (state.anchor.isConnected) state.anchor.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", closeOnPointer, true);
    document.addEventListener("keydown", closeOnKey, true);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    box.current?.focus({ preventScroll: true });
    return () => {
      document.removeEventListener("pointerdown", closeOnPointer, true);
      document.removeEventListener("keydown", closeOnKey, true);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [state]);

  const notes = Object.entries(state.notes);
  return createPortal(
    <div
      ref={box}
      id={popoverId}
      className="cs-popover pop"
      role="dialog"
      tabIndex={-1}
      aria-label={`“${state.token.word || "单词"}”的语流音变说明`}
      style={position ? { top: position.top, left: position.left } : { top: -9999, left: -9999 }}
    >
      {notes.length ? notes.map(([key, note]) => {
        const rule = resolvedRule(payload, key);
        return <section className="cs-popover-phenomenon" key={key}>
          <div className="cs-popover-phenomenon-head">
            <strong className="cs-popover-label">{note.label_zh || key}</strong>
            <span className={`cs-practice cs-practice-${note.practice === "produce" ? "produce" : "understand"}`}>{note.practice === "produce" ? "建议模仿" : "只需听懂"}</span>
            {note.register && <small className="cs-register">{note.register}</small>}
          </div>
          <p className="cs-popover-tip">{note.tip_zh}</p>
          {rule && <button type="button" className="cs-popover-more" onClick={() => { onClose(); onRule(rule); }}>查看规则详解 →</button>}
        </section>;
      }) : <p className="cs-popover-tip">这条音变暂未收录详细说明。</p>}
    </div>,
    document.body,
  );
}

export function ConnectedLine({ data, payload, onRule, highlightRuleId, wordProps }: {
  data: CSData;
  payload: Payload;
  onRule: (rule: Rule) => void;
  highlightRuleId?: string | null;
  wordProps?: (token: CSToken) => HTMLAttributes<HTMLSpanElement> & { "data-k"?: number };
}) {
  const line = useRef<HTMLDivElement>(null);
  const [popover, setPopover] = useState<{ token: CSToken; anchor: HTMLElement; notes: Record<string, PedagogyNote> } | null>(null);
  const links = data.links || [];

  useLayoutEffect(() => {
    const element = line.current;
    if (!element) return;
    const svg = element.querySelector<SVGSVGElement>(".cs-arc-svg");
    if (!svg) return;
    const draw = () => {
      const bounds = element.getBoundingClientRect();
      svg.setAttribute("viewBox", `0 0 ${bounds.width} ${bounds.height}`);
      svg.replaceChildren();
      const phones = new Map<string, HTMLElement>();
      element.querySelectorAll<HTMLElement>("[data-phone-id]").forEach(node => {
        if (node.dataset.phoneId) phones.set(node.dataset.phoneId, node);
      });
      for (const link of links) {
        const from = link.from_phone_id ? phones.get(link.from_phone_id) : undefined;
        const to = link.to_phone_id ? phones.get(link.to_phone_id) : undefined;
        if (!from || !to) continue;
        const a = from.getBoundingClientRect();
        const b = to.getBoundingClientRect();
        let pathData: string;
        if (Math.abs(a.bottom - b.bottom) < 8) {
          const x1 = a.left + a.width / 2 - bounds.left;
          const x2 = b.left + b.width / 2 - bounds.left;
          const y1 = a.bottom - bounds.top + 1;
          const y2 = b.bottom - bounds.top + 1;
          pathData = `M ${x1} ${y1} Q ${(x1 + x2) / 2} ${Math.max(y1, y2) + 9} ${x2} ${y2}`;
        } else {
          const x = a.right - bounds.left - 1;
          const y = a.bottom - bounds.top;
          pathData = `M ${x} ${y} Q ${x + 4} ${y + 6} ${x + 8} ${y}`;
        }
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        path.classList.add("cs-arc-path");
        path.dataset.linkType = link.type || "linking";
        path.setAttribute("d", pathData);
        svg.append(path);
      }
    };
    draw();
    let cleanup = () => {};
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(draw);
      observer.observe(element);
      cleanup = () => observer.disconnect();
    } else {
      window.addEventListener("resize", draw, { passive: true });
      cleanup = () => window.removeEventListener("resize", draw);
    }
    document.fonts?.ready.then(draw).catch(() => {});
    return cleanup;
  }, [data]);

  const tokenHasLink = (token: CSToken) => links.some(link =>
    link.from_phone_id?.startsWith(`p${token.idx}-`) || link.to_phone_id?.startsWith(`p${token.idx}-`));
  const tokenIsInteractive = (token: CSToken) => Boolean(token.phenomena?.length || tokenHasLink(token));
  const tokenIsHighlighted = (token: CSToken) => {
    if (!highlightRuleId) return false;
    if ((token.phenomena || []).some(key => resolvedRule(payload, key)?.id === highlightRuleId)) return true;
    return links.some(link => resolvedRule(payload, link.type)?.id === highlightRuleId
      && [link.from_phone_id, link.to_phone_id].some(id => id?.startsWith(`p${token.idx}-`)));
  };

  const openPopover = async (event: { stopPropagation(): void; currentTarget: EventTarget & HTMLElement }, token: CSToken) => {
    event.stopPropagation();
    const anchor = event.currentTarget;
    if (popover?.anchor === anchor) { setPopover(null); return; }
    try {
      const notes = await loadPedagogy();
      setPopover({ token, anchor, notes });
    } catch {
      setPopover({ token, anchor, notes: {} });
    }
  };

  const renderWord = (token: CSToken, text: string) => {
    const marks = [...(token.text_highlights || [])].sort((a, b) => a.start - b.start);
    const leading = (token.leading_punct || "").length;
    const parts: ReactNode[] = [];
    let cursor = 0;
    for (const mark of marks) {
      const start = Math.max(cursor, Math.min(text.length, leading + mark.start));
      const end = Math.max(start, Math.min(text.length, leading + mark.end));
      if (start > cursor) parts.push(text.slice(cursor, start));
      if (end > start) {
        const content = text.slice(start, end);
        const className = mark.tag === "elision" ? "cs-elision" : mark.tag === "unreleased" ? "cs-unreleased" : undefined;
        if (mark.tag === "unreleased" && tokenIsInteractive(token)) {
          parts.push(<span key={`${token.idx}-${mark.start}`} className={className} role="button" tabIndex={0}
            onClick={event => void openPopover(event, token)}
            onKeyDown={event => {
              if (event.key !== "Enter" && event.key !== " ") return;
              event.preventDefault();
              void openPopover(event, token);
            }}>{content}</span>);
        } else {
          parts.push(<span key={`${token.idx}-${mark.start}`} className={className}>{content}</span>);
        }
      }
      cursor = Math.max(cursor, end);
    }
    if (cursor < text.length) parts.push(text.slice(cursor));
    return parts;
  };

  const renderToken = (token: CSToken, text: string) => {
    const word = wordProps?.(token);
    const interactive = tokenIsInteractive(token);
    let surfaceOffset = 0;
    const surface = token.surface || "";
    const phones = (token.surface_phones || []).filter(phone => !phone.hidden).map((phone, index) => {
      const display = phone.display || phone.ipa || "";
      let stress = "";
      if (["'", ",", "ˈ", "ˌ"].includes(surface[surfaceOffset] || "")
        && surface.slice(surfaceOffset + 1, surfaceOffset + 1 + display.length) === display) {
        stress = surface[surfaceOffset++];
      }
      if (surface.slice(surfaceOffset, surfaceOffset + display.length) === display) surfaceOffset += display.length;
      return <span key={phone.id || index} className={phoneClass(phone)} data-phone-id={phone.id}>{stress + display}</span>;
    });
    const ipaClass = `cs-ipa${interactive ? " cs-interactive" : ""}`;
    const ipaContent = phones.length ? phones : `/${token.ipa}/`;
    return <span className={`cs-token${tokenIsHighlighted(token) ? " is-highlighted" : ""}`} key={`${token.idx}-${token.char_start}`} data-cs-token={token.idx}>
      <span {...word} className={word?.className ? `cs-word ${word.className}` : "cs-word"}>{renderWord(token, text)}</span>
      {interactive
        ? <button type="button" className={ipaClass} aria-haspopup="dialog" aria-expanded={popover?.token === token}
            onClick={event => void openPopover(event, token)}>{ipaContent}</button>
        : <span className={ipaClass}>{ipaContent}</span>}
    </span>;
  };

  const pieces: ReactNode[] = [];
  let cursor = 0;
  let groupKey: string | null = null;
  let group: ReactNode[] | null = null;
  const flushGroup = () => {
    if (!group) return;
    pieces.push(<span className="cs-merge-group" key={`group-${groupKey}-${pieces.length}`}>{group}</span>);
    group = null;
    groupKey = null;
  };
  for (const token of data.tokens || []) {
    const start = Math.max(cursor, token.char_start);
    const end = Math.max(start, token.char_end);
    const between = data.text.slice(cursor, start);
    const block = renderToken(token, data.text.slice(start, end) || token.text);
    const key = token.merge_group == null ? null : String(token.merge_group);
    if (key && key === groupKey && group) {
      group.push(between, block);
    } else {
      flushGroup();
      pieces.push(between);
      if (key) {
        groupKey = key;
        group = [block];
      } else {
        pieces.push(block);
      }
    }
    cursor = end;
  }
  flushGroup();
  if (cursor < data.text.length) pieces.push(data.text.slice(cursor));
  return <>
    <div className="cs-line" ref={line}>
      <svg className="cs-arc-svg" aria-hidden="true" />
      {pieces}
    </div>
    {popover && <PhenomenonPopover state={popover} payload={payload} onClose={() => setPopover(null)} onRule={onRule} />}
  </>;
}
