import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { Lesson } from "@/features/sentences/LessonContent";
import { LessonContent } from "@/features/sentences/LessonContent";
import type { Note } from "@/features/dictionary/types";
import type { ReaderCue, ReaderHighlight, ReaderNote } from "../types";

interface Props {
  open: boolean;
  cue: ReaderCue | null;
  cues: ReaderCue[];
  selected: number;
  lesson: Lesson | null;
  loading: boolean;
  error: string;
  engine: "local" | "api";
  saved: Set<string>;
  focusWords: Array<{ key: string; note: ReaderNote; cue: ReaderCue }>;
  highlights: ReaderHighlight[];
  onClose: () => void;
  onSelect: (cue: ReaderCue) => void;
  onJump: (index: number) => void;
  onDeleteHighlight: (id: string) => void;
  onEngine: (engine: "local" | "api") => void;
  onRetry: () => void;
  onWord: (note: Note, anchor: HTMLElement) => void;
  onToggleExpression: (phrase: string, explanation: string) => void;
}

export function ReaderSidePanel({
  open,
  cue,
  cues,
  selected,
  lesson,
  loading,
  error,
  engine,
  saved,
  focusWords,
  highlights,
  onClose,
  onSelect,
  onJump,
  onDeleteHighlight,
  onEngine,
  onRetry,
  onWord,
  onToggleExpression,
}: Props) {
  const [tab, setTab] = useState<"lesson" | "focus" | "notes">("lesson");
  const listRef = useRef<HTMLOListElement>(null);
  useEffect(() => {
    if (!open) return;
    const active = listRef.current?.querySelector<HTMLElement>("[aria-current=true]");
    active?.scrollIntoView({ block: "center" });
  }, [open, selected]);
  if (!open) return null;
  return <>
    <div className="reader-panel-backdrop" onClick={onClose} />
    <aside className="reader-panel" aria-label="精读面板">
      <div className="reader-panel-tabs">
        <button type="button" aria-pressed={tab === "lesson"} onClick={() => setTab("lesson")}>精讲</button>
        <button type="button" aria-pressed={tab === "focus"} onClick={() => setTab("focus")}>逐句</button>
        <button type="button" aria-pressed={tab === "notes"} onClick={() => setTab("notes")}>词句{focusWords.length + highlights.length ? ` ${focusWords.length + highlights.length}` : ""}</button>
        <button type="button" className="reader-panel-close" onClick={onClose} aria-label="关闭精读面板">×</button>
      </div>
      {tab === "notes" ? <div className="reader-focus">
        <p className="reader-focus-hint">本篇收藏的词句与高亮，点一条回到正文。</p>
        {highlights.length > 0 && <section><h3>高亮与笔记</h3><ol>{highlights.map(item => <li key={item.id} className="reader-note-item">
          <button type="button" onClick={() => onJump(item.cueIndex)}><span>{item.text}</span>{item.note && <small>{item.note}</small>}</button>
          <button type="button" className="reader-note-delete" aria-label="删除这条高亮" onClick={() => onDeleteHighlight(item.id)}>删除</button>
        </li>)}</ol></section>}
        {focusWords.length > 0 && <section><h3>重点词句</h3><ol>{focusWords.map(item => <li key={item.key}>
          <button type="button" onClick={() => onJump(item.cue.i)}><strong>{item.note.en || item.key.replace(/^\w:/, "")}</strong>{item.note.phonetic && <span>/{item.note.phonetic}/</span>}{item.note.zh && <small>{item.note.zh}</small>}</button>
        </li>)}</ol></section>}
        {!highlights.length && !focusWords.length && <div className="reader-panel-empty"><strong>还没有词句收藏</strong><p>选中正文创建高亮，或收藏查词结果后，这里会出现汇总。</p></div>}
      </div> : tab === "focus" ? <div className="reader-focus">
        <p className="reader-focus-hint">点一句跳到正文，再切到「精讲」查看结构。</p>
        <ol ref={listRef}>{cues.map(item => <li key={item.i}>
          <button type="button" aria-current={item.i === selected ? "true" : undefined} onClick={() => { onSelect(item); setTab("lesson"); }}>
            <span>{item.text}</span>
            {item.zh && <small>{item.zh}</small>}
          </button>
        </li>)}</ol>
      </div> : <div className="reader-lesson">
        <div className="reader-lesson-tools">
          <label>解析引擎<select value={engine} onChange={event => onEngine(event.target.value as "local" | "api")}><option value="local">本地解析</option><option value="api">AI 精讲</option></select></label>
          <Button size="xs" variant="outline" onClick={onRetry} disabled={!cue}>重新解析</Button>
        </div>
        {!cue ? <div className="reader-panel-empty"><strong>选择一句，开始精读</strong><p>点正文里的任意句子，再按「解析」。</p></div>
          : loading ? <p role="status">正在生成精讲…</p>
            : error ? <div role="alert" className="reader-panel-error"><p>{error}</p><Button size="xs" onClick={onRetry}>重试</Button></div>
              : lesson ? <><p className="reader-lesson-sentence">{cue.text}</p><LessonContent lesson={lesson} saved={saved} onWord={onWord} onToggleExpression={onToggleExpression} /></>
                : <p className="text-sm text-muted-foreground">还没有生成精讲。</p>}
      </div>}
    </aside>
  </>;
}
