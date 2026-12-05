import type { ReaderUnit } from "../types";
import { wordCount } from "../text";

function translationName(lang?: string) {
  if (!lang) return "译文";
  if (lang === "zh-CN" || lang.startsWith("zh")) return "中文译文";
  return `${lang} 译文`;
}

export function ReaderHeader({ unit, marks }: { unit: ReaderUnit; marks: number }) {
  const cues = unit.sentences || [];
  const words = wordCount(cues);
  const minutes = Math.max(1, Math.ceil(words / 200));
  const book = unit.classicBook;
  const prefix = [
    book?.title,
    book?.author,
    book?.firstPublishedYear ? `${book.firstPublishedYear}年首版` : "",
    unit.sourceName,
    unit.category,
    unit.published_at ? new Date(unit.published_at).toLocaleDateString("zh-CN") : "",
  ].filter(Boolean);
  const chapter = unit.chapterIndex !== undefined ? `第 ${unit.chapterIndex} 章` : "";
  const title = unit.displayTitle || unit.chapterTitle || unit.title || "未命名文章";
  return <header className="reader-head">
    <a className="reader-back" href={unit.bookId ? `#/reading?book=${encodeURIComponent(unit.bookId)}` : "#/reading"}>{unit.bookId ? "← 返回目录" : "← 返回阅读"}</a>
    {book?.title && <p className="reader-book">{book.title}{chapter ? ` · ${chapter}` : ""}</p>}
    <h1>{title}</h1>
    <p className="reader-meta">
      {prefix.length > 0 && <span>{prefix.join(" · ")}</span>}
      <span>{words} 词 · 约 {minutes} 分钟 · {marks} 处重点</span>
    </p>
    <p className="reader-translation-note">{translationName(unit.lang)}：{unit.translator === "local" ? "本地翻译" : unit.translatorModel || "API 翻译"}</p>
  </header>;
}
