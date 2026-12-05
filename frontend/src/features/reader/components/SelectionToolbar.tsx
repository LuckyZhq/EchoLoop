import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { ReaderHighlight } from "../types";

export interface HighlightDraft {
  cueIndex: number;
  start: number;
  end: number;
  text: string;
}

interface Props {
  containerRef: React.RefObject<HTMLElement | null>;
  enabled: boolean;
  onSave: (segments: HighlightDraft[], color: string, note: string) => Promise<unknown>;
  onUpdate: (highlight: ReaderHighlight, patch: { color?: string; note?: string }) => Promise<unknown>;
  onDelete: (highlight: ReaderHighlight) => Promise<unknown>;
  onNotice: (message: string) => void;
}

export interface SelectionToolbarHandle {
  edit: (highlight: ReaderHighlight, anchor: HTMLElement) => void;
}

const COLORS = [
  ["yellow", "暖米黄", "重点内容"],
  ["green", "薄荷绿", "好词好句"],
  ["blue", "天空蓝", "语法句式"],
  ["pink", "樱花粉", "难点易错"],
  ["purple", "淡紫", "思考批注"],
] as const;

function selectionSegments(container: HTMLElement, range: Range): HighlightDraft[] {
  const result: HighlightDraft[] = [];
  for (const sentence of container.querySelectorAll<HTMLElement>(".reader-sentence[data-cue]")) {
    if (!range.intersectsNode(sentence)) continue;
    const cueIndex = Number(sentence.dataset.cue);
    const text = sentence.querySelector(".reader-sentence-en")?.textContent || "";
    const hits = [...sentence.querySelectorAll<HTMLElement>("[data-s][data-e]")]
      .filter(element => range.intersectsNode(element))
      .map(element => {
        const word = element.closest<HTMLElement>(".reader-word");
        return { start: Number((word || element).dataset.s), end: Number((word || element).dataset.e) };
      })
      .filter(item => Number.isInteger(item.start) && Number.isInteger(item.end) && item.end > item.start);
    if (!hits.length) continue;
    const start = Math.min(...hits.map(item => item.start));
    const end = Math.max(...hits.map(item => item.end));
    if (end > start) result.push({ cueIndex, start, end, text: text.slice(start, end) });
  }
  return result;
}

export const SelectionToolbar = forwardRef<SelectionToolbarHandle, Props>(function SelectionToolbar({
  containerRef,
  enabled,
  onSave,
  onUpdate,
  onDelete,
  onNotice,
}, ref) {
  const [mode, setMode] = useState<"selection" | "edit">("selection");
  const [drafts, setDrafts] = useState<HighlightDraft[]>([]);
  const [editing, setEditing] = useState<ReaderHighlight | null>(null);
  const [rect, setRect] = useState<{ top: number; left: number } | null>(null);
  const [color, setColor] = useState("yellow");
  const [note, setNote] = useState("");
  const [noteOpen, setNoteOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const savedText = useRef("");

  useImperativeHandle(ref, () => ({
    edit(highlight, anchor) {
      const bounds = anchor.getBoundingClientRect();
      setMode("edit");
      setEditing(highlight);
      setDrafts([]);
      setColor(highlight.color || "yellow");
      setNote(highlight.note || "");
      setNoteOpen(Boolean(highlight.note));
      setRect({ top: bounds.top - 8, left: bounds.left + bounds.width / 2 });
      savedText.current = highlight.text || "";
    },
  }), []);

  useEffect(() => {
    if (!enabled) {
      setMode("selection");
      setDrafts([]);
      setEditing(null);
      setRect(null);
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    const onPointerUp = () => {
      window.setTimeout(() => {
        const selection = window.getSelection();
        const container = containerRef.current;
        if (!selection || selection.isCollapsed || !selection.rangeCount || !selection.toString().trim() || !container) return;
        const range = selection.getRangeAt(0);
        if (!container.contains(range.commonAncestorContainer)) return;
        const segments = selectionSegments(container, range);
        if (!segments.length) return;
        const bounds = range.getBoundingClientRect();
        setMode("selection");
        setEditing(null);
        setDrafts(segments);
        savedText.current = segments.map(item => item.text).join(" ");
        setColor("yellow");
        setNote("");
        setNoteOpen(false);
        setRect({ top: bounds.top - 8, left: bounds.left + bounds.width / 2 });
      }, 0);
    };
    const hide = () => { if (mode === "selection") setRect(null); };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setRect(null);
      setDrafts([]);
    };
    document.addEventListener("pointerup", onPointerUp);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", hide);
    document.addEventListener("scroll", hide, true);
    return () => {
      document.removeEventListener("pointerup", onPointerUp);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", hide);
      document.removeEventListener("scroll", hide, true);
    };
  }, [containerRef, enabled, mode]);

  useEffect(() => {
    if (!rect) return;
    const close = (event: PointerEvent) => {
      if (box.current?.contains(event.target as Node)) return;
      setRect(null);
      setDrafts([]);
      setEditing(null);
      setNoteOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [rect]);

  const apply = async (nextColor = color) => {
    if (busy) return;
    setBusy(true);
    try {
      if (mode === "edit" && editing) {
        await onUpdate(editing, { color: nextColor, note });
        setColor(nextColor);
        setEditing({ ...editing, color: nextColor, note });
        onNotice("标注已更新。");
      } else {
        await onSave(drafts, nextColor, note);
        window.getSelection()?.removeAllRanges();
        setRect(null);
        setDrafts([]);
        setNoteOpen(false);
        onNotice("已添加标注。");
      }
    } catch (reason) {
      onNotice(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!editing || busy) return;
    setBusy(true);
    try {
      await onDelete(editing);
      setRect(null);
      setEditing(null);
      onNotice("标注已删除。");
    } catch (reason) {
      onNotice(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(savedText.current);
      onNotice("已复制");
    } catch {
      onNotice("复制失败");
    }
  };

  if (!rect) return null;
  return createPortal(<div
    className="reader-hl-toolbar"
    ref={box}
    role="dialog"
    aria-label="划词标注工具栏"
    style={{ top: rect.top, left: rect.left }}
  >
    <div className="reader-hl-row">
      <span>{mode === "edit" ? "编辑标注" : "标注"}</span>
      {COLORS.map(([value, label, hint]) => <button
        type="button"
        key={value}
        className={`reader-hl-swatch hl-${value}`}
        aria-label={`${label}（${hint}）`}
        title={`${label} · ${hint}`}
        aria-pressed={color === value}
        onClick={() => void apply(value)}
      />)}
      <button type="button" aria-expanded={noteOpen} onClick={() => setNoteOpen(value => !value)}>备注</button>
      <button type="button" onClick={() => void copy()}>复制</button>
      {mode === "edit" && <button type="button" className="is-danger" onClick={() => void remove()} disabled={busy}>删除</button>}
    </div>
    {noteOpen && <div className="reader-hl-note">
      <input value={note} onChange={event => setNote(event.target.value)} onKeyDown={event => {
        if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
        if (event.key === "Enter") { event.preventDefault(); void apply(); }
      }} placeholder="写一句备注…" aria-label="标注备注" />
      <button type="button" onClick={() => void apply()} disabled={busy}>保存</button>
    </div>}
  </div>, document.body);
});
