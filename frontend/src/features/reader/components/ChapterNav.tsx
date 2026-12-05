import type { ReaderChapter } from "../types";

export function ChapterNav({
  chapters,
  current,
  completed,
  busy,
  onOpen,
  onComplete,
}: {
  chapters: ReaderChapter[];
  current?: number;
  completed: boolean;
  busy: boolean;
  onOpen: (chapter: ReaderChapter) => void;
  onComplete: () => void;
}) {
  const visible = chapters.filter(chapter => (chapter.section || "body") !== "hidden");
  const index = visible.findIndex(chapter => chapter.chapterIndex === current);
  if (index < 0) return null;
  const previous = visible[index - 1];
  const next = visible[index + 1];
  return <nav className="reader-chapter-nav" aria-label="章节导航">
    <div>
      <button type="button" disabled={!previous || busy} onClick={() => previous && onOpen(previous)}>← 上一章</button>
      <button type="button" disabled={completed || busy} onClick={onComplete}>{completed ? "本章已读" : "标记本章已读"}</button>
      <button type="button" disabled={!next || busy} onClick={() => next && onOpen(next)}>{next ? "下一章 →" : "已到末章"}</button>
    </div>
  </nav>;
}
