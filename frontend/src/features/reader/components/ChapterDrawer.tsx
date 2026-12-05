import { useEffect, useRef } from "react";
import type { ReaderChapter } from "../types";

function sectionLabel(section?: string) {
  if (section === "frontmatter") return "卷首";
  if (section === "backmatter") return "卷末";
  return "";
}

export function ChapterDrawer({
  open,
  chapters,
  current,
  loading,
  busy,
  error,
  completedChapters,
  onOpen,
  onClose,
}: {
  open: boolean;
  chapters: ReaderChapter[];
  current?: number;
  loading: boolean;
  busy?: boolean;
  error?: string;
  completedChapters?: number[];
  onOpen: (chapter: ReaderChapter) => void;
  onClose: () => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  const completed = new Set(chapters.filter(chapter => chapter.completedAt).map(chapter => chapter.chapterIndex));
  completedChapters?.forEach(index => completed.add(index));
  const isRead = (chapter: ReaderChapter) => completed.has(chapter.chapterIndex);
  return <div className="reader-drawer-backdrop" onClick={onClose}>
    <aside className="reader-drawer" role="dialog" aria-modal="true" aria-label="章节目录" onClick={event => event.stopPropagation()}>
      <header>
        <div><strong>章节目录</strong><span>{completed.size} / {chapters.length} 章已读</span></div>
        <button type="button" className="reader-drawer-close" onClick={onClose} ref={closeRef} aria-label="关闭目录">×</button>
      </header>
      {error && <p className="reader-drawer-status" role="alert">{error}</p>}
      {busy && <p className="reader-drawer-status" role="status">正在打开章节…</p>}
      {loading ? <p className="reader-drawer-status" role="status">正在载入目录…</p> : <ol className="reader-chapters">
        {chapters.filter(chapter => chapter.section !== "hidden").map(chapter => <li key={chapter.chapterIndex}>
          <button
            type="button"
            className={chapter.chapterIndex === current ? "is-current" : ""}
            aria-current={chapter.chapterIndex === current ? "page" : undefined}
            disabled={busy}
            onClick={() => onOpen(chapter)}
          >
            <span className="reader-chapter-index">{chapter.chapterIndex}</span>
            <span className="reader-chapter-title">{chapter.displayTitle || chapter.title || `第 ${chapter.chapterIndex} 章`}</span>
            <span className="reader-chapter-meta">{sectionLabel(chapter.section)}{isRead(chapter) ? " · 已读" : chapter.pageStart ? ` · P.${chapter.pageStart}${chapter.pageEnd && chapter.pageEnd !== chapter.pageStart ? `–${chapter.pageEnd}` : ""}` : ""}</span>
          </button>
        </li>)}
      </ol>}
    </aside>
  </div>;
}
