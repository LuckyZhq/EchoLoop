import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Badge, EmptyState, Notice, PageHeader, Progress } from "@/components/ui/page";
import { api, legacyUrl } from "@/lib/api";
import { subscribeJob, type JobState } from "@/lib/jobs";

type Tab = "periodicals" | "classics" | "mine";
interface Periodical {
  id: string; title: string; category?: string; topic?: string; sourceName?: string; coverImageUrl?: string; coverImageLocal?: string;
  cefr?: string; levelLabel?: string; level?: string;
  contentCached?: boolean; articleId?: string | null; wordCount?: number; readAt?: number; publishedAt?: string; summary?: string;
}
interface Periodicals { categories: string[]; periodicals: Periodical[]; total: number; syncing?: boolean }
interface Chapter {
  chapterIndex: number; title: string; displayTitle?: string; customTitle?: string; section?: "frontmatter" | "body" | "backmatter" | "hidden";
  bodyIndex?: number | null; wordCount?: number; pageStart?: string; pageEnd?: string; pageSource?: string; customPageStart?: string;
  preview?: string; epubPageStart?: string; epubPageEnd?: string;
  articleId?: string; readAt?: number; completedAt?: number;
}
interface Book {
  id: string; title: string; zhTitle?: string; author?: string; description?: string; cover?: string; accentColor?: string; removable?: boolean;
  sourceHash?: string; wordCount?: number; totalChapters?: number; bodyChapters?: number; completedChapters?: number; completedBodyChapters?: number;
  frontmatterChapters?: number; language?: string;
  lastReadAt?: number; chapters?: Chapter[]; structure?: { mode?: string; bodyStartChapter?: number; bodyStartPage?: number; wordsPerPage?: number };
  metadata?: { firstPublishedYear?: number; originalLanguage?: string; translator?: string; [key: string]: unknown };
  resumeChapter?: Chapter | null; lastReadChapterId?: string | null;
  readingProgress?: { completed_chapters?: number[]; last_chapter_index?: number; updated_at?: string };
}
interface Article {
  id: string; title: string; preview?: string; wordCount: number; sentenceCount: number; translator?: string; translatorModel?: string;
  created: number; ai?: boolean; section?: string;
}
interface Candidate { title: string; authors?: string[]; firstPublishedYear?: number; editionDate?: string; publisher?: string; languages?: string[]; provider: string; [key: string]: unknown }
interface StructureDraft {
  chapterIndex: number; title: string; customTitle: string; section: Chapter["section"]; customPageStart: string; wordCount: number;
  preview?: string; epubPageStart?: string; epubPageEnd?: string; bodyIndex?: number | null; estimatedPage?: string;
}
const CHAPTERS_PER_PAGE = 20;
const langNames: Record<string, string> = { en: "英文", fr: "法文", de: "德文", es: "西班牙文", it: "意大利文", ru: "俄文", ja: "日文", zh: "中文", la: "拉丁文", el: "希腊文", grc: "古希腊文", pt: "葡萄牙文", ar: "阿拉伯文" };
const providerNames: Record<string, string> = { open_library: "Open Library", google_books: "Google Books", gutendex: "Gutendex" };

function bookStats(book: Book) {
  if (book.chapters?.length) {
    const body = book.chapters.filter(chapter => (chapter.section || "body") === "body");
    const completed = new Set(book.readingProgress?.completed_chapters || []);
    return { total: body.length, completed: body.filter(chapter => !!chapter.completedAt || completed.has(chapter.chapterIndex)).length };
  }
  const total = book.bodyChapters ?? book.totalChapters ?? 0;
  return { total, completed: Math.min(total, book.completedBodyChapters ?? book.completedChapters ?? 0) };
}
function chapterPageFor(book: Book) {
  const resume = nextChapterFor(book);
  if (!resume || (resume.section || "body") !== "body") return 1;
  const body = (book.chapters || []).filter(chapter => (chapter.section || "body") === "body");
  return Math.max(1, Math.ceil((body.findIndex(chapter => chapter.chapterIndex === resume.chapterIndex) + 1) / CHAPTERS_PER_PAGE));
}
function formatChapterPageLabel(chapter: Chapter) {
  if (!chapter.pageStart) return "";
  const range = chapter.pageEnd && chapter.pageEnd !== chapter.pageStart ? `${chapter.pageStart}–${chapter.pageEnd}` : chapter.pageStart;
  return chapter.pageSource === "estimated" ? `约 P.${range}` : `P.${range}`;
}
function isBookStarted(book: Book) {
  const stats = bookStats(book);
  return Boolean(book.lastReadChapterId || stats.completed > 0 || (book.completedChapters || 0) > 0 || (book.readingProgress?.updated_at && Number(book.readingProgress?.last_chapter_index) > 0));
}
function nextChapterFor(book: Book) {
  const progress = book.readingProgress;
  const stats = bookStats(book);
  const visible = (book.chapters || []).filter(chapter => (chapter.section || "body") !== "hidden");
  const body = visible.filter(chapter => (chapter.section || "body") === "body");
  if (progress?.updated_at && Number.isInteger(progress.last_chapter_index) && Number(progress.last_chapter_index) > 0) {
    if (stats.total > 0 && stats.completed >= stats.total) return null;
    if (!book.chapters) return book.resumeChapter || null;
    const completed = new Set(progress.completed_chapters || []);
    const isDone = (chapter: Chapter) => !!chapter.completedAt || completed.has(chapter.chapterIndex);
    const current = book.chapters.find(chapter => chapter.chapterIndex === progress.last_chapter_index);
    if (current && (current.section || "body") !== "hidden" && !isDone(current)) return current;
    const position = current ? book.chapters.indexOf(current) : -1;
    return (position >= 0 ? book.chapters.slice(position + 1).find(chapter => (chapter.section || "body") !== "hidden" && !isDone(chapter)) : null)
      || body.find(chapter => !isDone(chapter)) || visible.find(chapter => !isDone(chapter)) || null;
  }
  if (!book.chapters) return isBookStarted(book) ? (book.resumeChapter || null) : null;
  if (!book.lastReadChapterId || (body.length > 0 && body.every(chapter => !!chapter.completedAt))) return null;
  const index = book.chapters.findIndex(chapter => chapter.articleId === book.lastReadChapterId);
  if (index < 0) return null;
  const last = book.chapters[index];
  if ((last.section || "body") !== "hidden" && !last.completedAt) return last;
  return book.chapters.slice(index + 1).find(chapter => (chapter.section || "body") !== "hidden" && !chapter.completedAt)
    || body.find(chapter => !chapter.completedAt) || visible.find(chapter => !chapter.completedAt) || null;
}
function bookRecentTs(book: Book) {
  const updated = book.readingProgress?.updated_at ? Date.parse(book.readingProgress.updated_at) : 0;
  const server = Number(book.lastReadAt) ? Number(book.lastReadAt) * 1000 : 0;
  return Math.max(Number.isFinite(updated) ? updated : 0, Number.isFinite(server) ? server : 0);
}
function resumeActionText(book: Book, chapter: Chapter | null, allDone: boolean) {
  if (allDone) return "重新开始阅读";
  if (!chapter || !isBookStarted(book)) return "开始阅读";
  const section = chapter.section || "body";
  if (section === "frontmatter") return "继续阅读前言";
  if (section === "backmatter") return "继续阅读附录";
  const number = chapter.bodyIndex || chapter.chapterIndex;
  return (book.frontmatterChapters || 0) > 0 ? `继续阅读正文第 ${number} 章` : `继续阅读第 ${number} 章`;
}
function bookMetaParts(book: Book, includeAuthor = true) {
  const meta = book.metadata || {};
  const parts: string[] = [];
  if (includeAuthor && book.author) parts.push(book.author);
  if (meta.firstPublishedYear) parts.push(`${meta.firstPublishedYear}年首版`);
  if (meta.originalLanguage) parts.push(`原著 ${langNames[meta.originalLanguage] || String(meta.originalLanguage).toUpperCase()}`);
  if (book.language) parts.push(`文本 ${langNames[book.language] || String(book.language).toUpperCase()}`);
  if (meta.translator) parts.push(`译者 ${meta.translator}`);
  return parts;
}
function chapterPageItems(current: number, total: number) {
  const numbers = [...new Set([1, total, current - 1, current, current + 1].filter(number => number >= 1 && number <= total))].sort((a, b) => a - b);
  const items: (number | "...")[] = [];
  numbers.forEach((number, index) => {
    if (index > 0) {
      const gap = number - numbers[index - 1];
      if (gap === 2) items.push(numbers[index - 1] + 1);
      else if (gap > 2) items.push("...");
    }
    items.push(number);
  });
  return items;
}
function computeDraftPages(draft: StructureDraft[], bodyStartPage: number, wordsPerPage: number): StructureDraft[] {
  const startPage = Math.max(1, Number(bodyStartPage) || 1);
  const density = Math.max(50, Math.min(2000, Number(wordsPerPage) || 250));
  const items: StructureDraft[] = draft.map(chapter => ({ ...chapter, bodyIndex: null, estimatedPage: "" }));
  const body = items.filter(chapter => chapter.section === "body");
  let counter = 0;
  for (const chapter of items) {
    chapter.bodyIndex = chapter.section === "body" ? ++counter : null;
    if (chapter.section !== "body") chapter.estimatedPage = chapter.customPageStart.trim() || chapter.epubPageStart || "";
  }
  const positive = (value?: string) => /^[1-9]\d*$/.test(String(value || "").trim()) ? Number(String(value).trim()) : null;
  const anchors: [number, number][] = [];
  body.forEach((chapter, index) => { const page = positive(chapter.customPageStart); if (page !== null) anchors.push([index, page]); });
  const limit = anchors.length ? anchors[0][0] : body.length;
  let cursor = startPage;
  for (let index = 0; index < limit; index++) {
    const chapter = body[index];
    if (chapter.customPageStart.trim()) chapter.estimatedPage = chapter.customPageStart;
    else if (chapter.epubPageStart) {
      chapter.estimatedPage = chapter.epubPageStart;
      const end = positive(chapter.epubPageEnd) || positive(chapter.epubPageStart);
      if (end !== null) cursor = Math.max(cursor, end + 1);
    } else {
      chapter.estimatedPage = `约 ${cursor}`;
      cursor += Math.max(1, Math.round((chapter.wordCount || 0) / density));
    }
  }
  for (let a = 0; a < anchors.length - 1; a++) {
    const [indexA, pageA] = anchors[a], [indexB, pageB] = anchors[a + 1];
    const span = Math.max(0, pageB - pageA);
    const weights = body.slice(indexA, indexB).map(chapter => Math.max(1, chapter.wordCount || 0));
    const total = weights.reduce((sum, weight) => sum + weight, 0) || 1;
    let previous = pageA, cumulative = weights[0];
    body[indexA].estimatedPage = String(pageA);
    for (let index = indexA + 1, offset = 1; index < indexB; index++, offset++) {
      const chapter = body[index];
      if (!chapter.customPageStart.trim()) {
        const estimated = Math.max(previous, Math.min(pageB, pageA + Math.round(span * cumulative / total)));
        chapter.estimatedPage = `约 ${estimated}`;
        previous = estimated;
      } else chapter.estimatedPage = chapter.customPageStart.trim();
      cumulative += weights[offset];
    }
  }
  if (anchors.length) {
    const [lastIndex, lastPage] = anchors[anchors.length - 1];
    let tail = lastPage + Math.max(1, Math.round((body[lastIndex].wordCount || 0) / density));
    body[lastIndex].estimatedPage = String(lastPage);
    for (let index = lastIndex + 1; index < body.length; index++) {
      const chapter = body[index];
      if (chapter.customPageStart.trim()) chapter.estimatedPage = chapter.customPageStart.trim();
      else { chapter.estimatedPage = `约 ${tail}`; tail += Math.max(1, Math.round((chapter.wordCount || 0) / density)); }
    }
  }
  return items;
}
function runJob(initial: JobState, onUpdate?: (job: JobState) => void) {
  return new Promise<JobState>((resolve, reject) => subscribeJob(initial.id, { onUpdate, onDone: resolve, onError: reject }));
}
function routeParam(name: string) {
  const query = location.hash.split("?")[1] || "";
  return new URLSearchParams(query).get(name);
}
function readListState(): { tab?: Tab; topic?: string; scrollY?: number } {
  try { return JSON.parse(sessionStorage.getItem("readingListState") || "{}"); } catch { return {}; }
}
function syncRoute(tab: Tab, topic: string, book: string | null) {
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  params.set("tab", tab);
  if (topic) params.set("topic", topic); else params.delete("topic");
  if (book) params.set("book", book); else params.delete("book");
  history.replaceState(history.state, "", `#/reading?${params}`);
}

export function ReadingLibrary() {
  const savedList = useRef(readListState()).current;
  const initialBook = useRef(routeParam("book")).current;
  const initialTopic = useRef(routeParam("topic") || savedList.topic || "").current;
  const restoredScroll = useRef(false);
  const initialBookOpened = useRef(false);
  const chapterPages = useRef(new Map<string, number>());
  const [tab, setTab] = useState<Tab>(() => {
    if (initialBook) return "classics";
    const requested = routeParam("tab") as Tab | null;
    if (requested === "periodicals" || requested === "classics" || requested === "mine") return requested;
    const saved = savedList.tab || (localStorage.getItem("readingTab") as Tab | null);
    return saved === "periodicals" || saved === "classics" || saved === "mine" ? saved : "periodicals";
  });
  const [periodicals, setPeriodicals] = useState<Periodicals>({ categories: [], periodicals: [], total: 0 });
  const [topic, setTopic] = useState(initialTopic);
  const [books, setBooks] = useState<Book[]>([]);
  const [selectedBookId, setSelectedBookId] = useState<string | null>(initialBook);
  const [articles, setArticles] = useState<Article[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [job, setJob] = useState<JobState | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [engineHint, setEngineHint] = useState("");
  const [deleteBook, setDeleteBook] = useState<Book | null>(null);
  const [deleteArticle, setDeleteArticle] = useState<Article | null>(null);
  const [overwriteFile, setOverwriteFile] = useState<File | null>(null);
  const [structureBook, setStructureBook] = useState<Book | null>(null);
  const [structureDraft, setStructureDraft] = useState<StructureDraft[]>([]);
  const [bodyStartPage, setBodyStartPage] = useState(1);
  const [wordsPerPage, setWordsPerPage] = useState(250);
  const [chapterPage, setChapterPage] = useState(1);
  const [metaBook, setMetaBook] = useState<Book | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [candidateQuery, setCandidateQuery] = useState("");
  const [metaStatus, setMetaStatus] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const loadPeriodicals = () => api<Periodicals>("/api/periodicals").then(setPeriodicals);
  const loadBooks = async (summary = true) => {
    const list = await api<Book[]>(`/api/classics${summary ? "?summary=1" : ""}`);
    await Promise.all(list.map(async item => {
      try {
        const progress = await api<NonNullable<Book["readingProgress"]>>(`/api/classics/${encodeURIComponent(item.id)}/progress`);
        item.readingProgress = progress;
        if (item.completedBodyChapters == null) item.completedChapters = progress.completed_chapters?.length ?? item.completedChapters;
      } catch { /* keep summary data */ }
    }));
    const sorted = [...list].sort((a, b) => bookRecentTs(b) - bookRecentTs(a));
    setBooks(sorted);
    return sorted;
  };
  const loadArticles = async () => setArticles((await api<Article[]>("/api/reading")).filter(item => item.section === "custom"));
  useEffect(() => {
    setLoading(true); setError("");
    Promise.all([loadPeriodicals(), loadBooks(), loadArticles(), Promise.resolve()]).catch(reason => setError(String(reason.message || reason))).finally(() => {
      setLoading(false);
      if (!restoredScroll.current && !initialBook) {
        restoredScroll.current = true;
        requestAnimationFrame(() => window.scrollTo(0, Number(savedList.scrollY) || 0));
      }
    });
    api<{ engine: string; model?: string; provider?: string }>("/api/settings").then(settings => setEngineHint(settings.engine === "api" ? `翻译：${settings.model || settings.provider || "API"}` : "翻译：本地（离线）")).catch(() => undefined);
  }, []);
  useEffect(() => {
    if (!selectedBookId || initialBookOpened.current) return;
    const summary = books.find(item => item.id === selectedBookId);
    if (!summary) return;
    initialBookOpened.current = true;
    void openBook(summary);
  }, [books, selectedBookId]);
  useEffect(() => {
    let timer = 0;
    const save = () => {
      try { sessionStorage.setItem("readingListState", JSON.stringify({ tab, topic, scrollY: window.scrollY })); } catch { /* ignore */ }
    };
    const onScroll = () => { window.clearTimeout(timer); timer = window.setTimeout(save, 100); };
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("pagehide", save);
    return () => { window.removeEventListener("scroll", onScroll); window.removeEventListener("pagehide", save); window.clearTimeout(timer); };
  }, [tab, topic]);
  const chooseTab = (value: Tab) => {
    setTab(value); localStorage.setItem("readingTab", value); setSelectedBookId(null);
    syncRoute(value, topic, null);
  };
  const chooseTopic = (value: string) => { setTopic(value); syncRoute(tab, value, selectedBookId); };

  const syncPeriodicals = async () => {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ added: number; total: number; cooldown?: boolean; waitSec?: number; errors?: string[] }>("/api/periodicals/sync", { method: "POST", body: "{}" });
      await loadPeriodicals();
      setNotice(result.cooldown ? `刷新过于频繁，请 ${result.waitSec ?? 0} 秒后再试。` : `已同步 ${result.added} 篇新外刊（共 ${result.total} 篇）${result.errors?.length ? `；${result.errors.length} 个来源获取失败${result.errors.length ? `：${result.errors.slice(0, 2).join("；")}` : ""}` : ""}`);
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const submitArticle = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (!text.trim()) { setError("请先粘贴英文文章。"); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await api<JobState>("/api/reading", { method: "POST", body: JSON.stringify({ title, text }) });
      setJob(created);
      const done = await runJob(created, setJob);
      setBusy(false); setText(""); setTitle(""); setJob(null); setNotice("文章已创建。");
      await loadArticles();
      if (done.articleId) location.href = legacyUrl(`/reading/${encodeURIComponent(String(done.articleId))}`);
    } catch (reason) { setBusy(false); setError(String((reason as Error).message || reason)); }
  };
  const importEpub = async (file: File, overwrite = false) => {
    if (!/\.epub$/i.test(file.name) || !file.size || file.size > 50 * 1024 * 1024) { setError("请选择不超过 50 MB 的有效 EPUB 文件。"); return; }
    setBusy(true); setError(""); setNotice(""); setJob(null);
    try {
      const response = await fetch(`/api/classics/import?filename=${encodeURIComponent(file.name)}${overwrite ? "&overwrite=1" : ""}`, {
        method: "POST", headers: { "Content-Type": "application/epub+zip", "X-EchoLoop-UI": "zh-CN" }, body: file,
      });
      const initial = await response.json().catch(() => ({})) as JobState & { error?: string };
      if (!response.ok) throw new Error(initial.error || `请求失败 ${response.status}`);
      setJob(initial);
      const done = await runJob(initial, setJob);
      setBusy(false); setJob(null);
      await loadBooks();
      if (done.skipped) { setOverwriteFile(file); return; }
      setNotice(done.error || "EPUB 导入完成。");
    } catch (reason) { setBusy(false); setError(String((reason as Error).message || reason)); }
  };
  const onFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) void importEpub(file);
  };
  const openChapter = async (book: Book, chapter: Chapter) => {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ articleId?: string; job?: JobState; error?: string }>("/api/classics/open", { method: "POST", body: JSON.stringify({ bookId: book.id, chapterIndex: chapter.chapterIndex }) });
      if (result.articleId) { location.href = legacyUrl(`/reading/${encodeURIComponent(result.articleId)}`); return; }
      if (!result.job) throw new Error(result.error || "无法打开章节");
      setJob(result.job);
      const done = await runJob(result.job, setJob);
      const all = await api<Article[]>("/api/reading");
      const article = all.find(item => item.section === "classic" && (item as Article & { bookId?: string }).bookId === book.id && (item as Article & { chapterIndex?: number }).chapterIndex === chapter.chapterIndex);
      if (article) location.href = legacyUrl(`/reading/${encodeURIComponent(article.id)}`);
      else setNotice(done.error || "章节已处理，请返回书架重试。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const openBook = async (book: Book) => {
    try {
      const full = await api<Book[]>(`/api/classics`).then(list => list.find(item => item.id === book.id));
      const target = full || book;
      setStructureBook(null);
      setSelectedBookId(target.id);
      const savedPage = chapterPages.current.get(target.id) || chapterPageFor(target);
      setChapterPage(savedPage);
      syncRoute(tab, topic, target.id);
      setBooks(previous => previous.map(item => item.id === target.id ? target : item));
    } catch (reason) { setError(String((reason as Error).message || reason)); }
  };
  const removeBook = async () => {
    if (!deleteBook) return;
    setBusy(true);
    try {
      await api(`/api/classics/${encodeURIComponent(deleteBook.id)}`, { method: "DELETE" });
      setDeleteBook(null); setSelectedBookId(null); setNotice("已删除本书。"); await loadBooks();
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const removeArticle = async () => {
    if (!deleteArticle) return;
    setBusy(true);
    try {
      await api(`/api/reading/${encodeURIComponent(deleteArticle.id)}`, { method: "DELETE" });
      setDeleteArticle(null); setNotice("文章已删除，已收藏的词句会保留。"); await loadArticles();
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const editStructure = async (book: Book) => {
    try {
      const list = await api<Chapter[]>(`/api/classics/${encodeURIComponent(book.id)}/chapters`);
      setStructureBook({ ...book, chapters: list });
      setStructureDraft(list.map(chapter => ({
        chapterIndex: chapter.chapterIndex, title: chapter.title, customTitle: chapter.customTitle || "", section: chapter.section || "body",
        customPageStart: chapter.customPageStart || "", wordCount: chapter.wordCount || 0, preview: chapter.preview,
        epubPageStart: chapter.epubPageStart, epubPageEnd: chapter.epubPageEnd,
      })));
      setBodyStartPage(Number(book.structure?.bodyStartPage) || 1);
      setWordsPerPage(Number(book.structure?.wordsPerPage) || 250);
    } catch (reason) { setError(String((reason as Error).message || reason)); }
  };
  const saveStructure = async () => {
    if (!structureBook) return;
    if (!Number.isInteger(bodyStartPage) || bodyStartPage < 1) { setError("正文第 1 章起始页码必须是大于 0 的整数。"); return; }
    if (!Number.isInteger(wordsPerPage) || wordsPerPage < 50 || wordsPerPage > 2000) { setError("估算密度（词/页）需在 50 到 2000 之间。"); return; }
    if (!structureDraft.some(chapter => chapter.section === "body")) { setError("至少需要保留 1 个正文章节。"); return; }
    setBusy(true);
    try {
      const updated = await api<Book>(`/api/classics/${encodeURIComponent(structureBook.id)}/structure`, { method: "POST", body: JSON.stringify({
        bodyStartPage, wordsPerPage,
        chapters: structureDraft.map(chapter => ({ chapterIndex: chapter.chapterIndex, customTitle: chapter.customTitle, section: chapter.section, customPageStart: chapter.customPageStart })),
      }) });
      setBooks(previous => previous.map(book => book.id === updated.id ? { ...book, ...updated } : book));
      chapterPages.current.delete(updated.id);
      if (selectedBookId === updated.id) setChapterPage(chapterPageFor({ ...structureBook, ...updated }));
      setStructureBook(null); setNotice("已保存目录与页码配置。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const resetStructure = async () => {
    if (!structureBook) return;
    setBusy(true); setError("");
    try {
      const updated = await api<Book & { chapters: Chapter[] }>(`/api/classics/${encodeURIComponent(structureBook.id)}/structure`, { method: "POST", body: JSON.stringify({ resetAuto: true }) });
      setStructureBook({ ...structureBook, ...updated });
      setStructureDraft((updated.chapters || []).map(chapter => ({
        chapterIndex: chapter.chapterIndex, title: chapter.title, customTitle: chapter.customTitle || "", section: chapter.section || "body",
        customPageStart: chapter.customPageStart || "", wordCount: chapter.wordCount || 0, preview: chapter.preview,
        epubPageStart: chapter.epubPageStart, epubPageEnd: chapter.epubPageEnd,
      })));
      setBodyStartPage(Number(updated.structure?.bodyStartPage) || 1);
      setWordsPerPage(Number(updated.structure?.wordsPerPage) || 250);
      chapterPages.current.delete(updated.id);
      setBooks(previous => previous.map(book => book.id === updated.id ? { ...book, ...updated } : book));
      setNotice("已恢复自动识别。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const refreshMetadata = async (book: Book) => {
    setBusy(true); setError("");
    try {
      const result = await api<{ status?: string; author?: string; metadata?: Book["metadata"]; description?: string; candidates?: Candidate[]; updatedFields?: string[]; error?: string }>(`/api/classics/${encodeURIComponent(book.id)}/metadata/refresh`, { method: "POST", body: "{}" });
      if (result.error) throw new Error(result.error);
      const merged = { ...book, ...(result.author ? { author: result.author } : {}), ...(result.metadata ? { metadata: result.metadata } : {}), ...(result.description ? { description: result.description } : {}) };
      setBooks(previous => previous.map(item => item.id === book.id ? merged : item));
      if (result.updatedFields?.length) setNotice("已更新书籍元信息。");
      else if (result.status === "failed") setError("外部元数据服务暂不可用，请检查网络或代理设置。");
      else { setMetaBook(merged); setCandidates(result.candidates || []); setCandidateQuery(merged.title); setMetaStatus(result.candidates?.length ? `找到 ${result.candidates.length} 条候选记录，请选择最匹配的一本。` : "按当前书名未查到匹配项，可修改英文书名后重试。"); }
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const searchMetadata = async () => {
    if (!metaBook || !candidateQuery.trim()) return;
    setBusy(true);
    try {
      const result = await api<{ candidates?: Candidate[]; allFailed?: boolean }>(`/api/classics/${encodeURIComponent(metaBook.id)}/metadata/search`, { method: "POST", body: JSON.stringify({ query: candidateQuery }) });
      setCandidates(result.candidates || []);
      setMetaStatus(result.allFailed ? "外部元数据服务暂不可用，请检查网络或代理设置。" : result.candidates?.length ? `找到 ${result.candidates.length} 条候选记录，请选择最匹配的一本。` : "未找到匹配书目，可尝试精简或改用英文原名搜索。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const applyMetadata = async (candidate: Candidate) => {
    if (!metaBook) return;
    setBusy(true);
    try {
      const result = await api<{ author?: string; metadata?: Book["metadata"]; description?: string; updatedFields?: string[] }>(`/api/classics/${encodeURIComponent(metaBook.id)}/metadata/apply`, { method: "POST", body: JSON.stringify({ candidate }) });
      setBooks(previous => previous.map(item => item.id === metaBook.id ? { ...item, ...result } : item));
      setMetaBook(null); setNotice(result.updatedFields?.length ? "已更新书籍元信息。" : "所选书目暂无更多可补充字段。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };

  const selectedBook = books.find(book => book.id === selectedBookId) || null;
  const filteredPeriodicals = periodicals.periodicals.filter(item => !topic || (item.category || item.topic) === topic);
  const topics = periodicals.categories.length ? periodicals.categories : [...new Set(periodicals.periodicals.map(item => item.category || item.topic).filter(Boolean) as string[])];
  const visibleChapters = (selectedBook?.chapters || []).filter(chapter => (chapter.section || "body") !== "hidden");
  const front = visibleChapters.filter(chapter => chapter.section === "frontmatter");
  const body = visibleChapters.filter(chapter => (chapter.section || "body") === "body");
  const back = visibleChapters.filter(chapter => chapter.section === "backmatter");
  const totalPages = Math.max(1, Math.ceil(body.length / CHAPTERS_PER_PAGE));
  const page = Math.min(chapterPage, totalPages);
  const visibleBody = body.slice((page - 1) * CHAPTERS_PER_PAGE, page * CHAPTERS_PER_PAGE);
  const stats = selectedBook ? bookStats(selectedBook) : { total: 0, completed: 0 };
  const resume = selectedBook ? nextChapterFor(selectedBook) || body[0] || visibleChapters[0] || null : null;
  const bodyStartPageNumber = Math.max(1, Number(bodyStartPage) || 1);
  const bodyWords = structureDraft.filter(chapter => chapter.section === "body").reduce((sum, chapter) => sum + chapter.wordCount, 0);
  const structurePreview = computeDraftPages(structureDraft, bodyStartPageNumber, wordsPerPage);
  const structureCounts = structureDraft.reduce<Record<NonNullable<Chapter["section"]>, number>>((counts, chapter) => {
    const section = chapter.section || "body";
    counts[section] += 1;
    return counts;
  }, { frontmatter: 0, body: 0, backmatter: 0, hidden: 0 });

  return <div className="page-stack" data-testid="reading-library">
    <PageHeader title="文章精读" description="精选外刊与经典名著，支持逐句精读、重点短语标注与即点即查。" actions={<span className="text-sm text-muted-foreground">{periodicals.total ? `外刊 ${periodicals.total} 篇` : ""}</span>} />
    <div className="segmented-tabs" role="tablist" aria-label="文章分类" onKeyDown={event => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const values: Tab[] = ["periodicals", "classics", "mine"];
      const current = values.indexOf(tab);
      const next = event.key === "Home" ? 0 : event.key === "End" ? values.length - 1 : (current + (event.key === "ArrowRight" ? 1 : -1) + values.length) % values.length;
      chooseTab(values[next]);
      requestAnimationFrame(() => document.querySelectorAll<HTMLButtonElement>(".segmented-tabs [role=tab]")[next]?.focus());
    }}>{([["periodicals", "外刊精读"], ["classics", "经典名著"], ["mine", "我的文章"]] as [Tab, string][]).map(([value, label]) => <button key={value} role="tab" type="button" aria-selected={tab === value} tabIndex={tab === value ? 0 : -1} className={tab === value ? "active" : ""} onClick={() => chooseTab(value)}>{label}</button>)}</div>
    {error && <Notice kind="error" retry={() => { setError(""); void Promise.all([loadPeriodicals(), loadBooks(), loadArticles()]); }}>{error}</Notice>}
    {notice && <Notice kind="success">{notice}</Notice>}
    {job && <div className="job-card"><div className="job-heading"><div><strong>{job.title || job.url || "正在处理"}</strong><p role="status">{String(job.stageLabel || job.stage || "")}</p></div><span>{Math.round(job.progress ?? job.percent ?? 0)}%</span></div><Progress value={Number(job.progress ?? job.percent ?? 0)} label="处理进度" />{job.error && <Notice kind="error">{job.error}</Notice>}</div>}

    {tab === "periodicals" && <section className="periodicals-section">
      <div className="section-heading"><div className="topic-chips"><button type="button" className={!topic ? "active" : ""} aria-pressed={!topic} onClick={() => chooseTopic("")}>全部</button>{topics.map(item => <button key={item} type="button" className={topic === item ? "active" : ""} aria-pressed={topic === item} onClick={() => chooseTopic(item)}>{item}</button>)}</div><div className="flex items-center gap-2"><span className="text-xs text-muted-foreground">{topic || "全部"} · {filteredPeriodicals.length} 篇</span><Button size="sm" variant="outline" disabled={busy} onClick={syncPeriodicals}>{busy ? "正在刷新…" : "刷新外刊"}</Button></div></div>
      {loading ? <p role="status" className="text-sm text-muted-foreground">正在读取外刊…</p> : filteredPeriodicals.length ? <div className="periodical-grid">{filteredPeriodicals.map(item => {
        const source = item.sourceName || item.cefr || item.levelLabel || item.level || "";
        return <article key={item.id} className={`periodical-card${item.articleId ? " opened" : ""}`}><a href={legacyUrl(`/reading/${encodeURIComponent(item.articleId || item.id)}`)}>{item.coverImageLocal || item.coverImageUrl ? <img src={item.coverImageLocal || item.coverImageUrl} alt="" loading="lazy" /> : <span className="periodical-cover-placeholder">{item.category || item.topic || "阅读"}</span>}<div className="periodical-info"><div className="flex flex-wrap gap-1"><Badge tone="info">{item.category || item.topic || "其他"}</Badge>{source && <Badge>{source}</Badge>}</div><strong>{item.title}</strong><small>{item.contentCached || item.articleId ? `${item.wordCount || 0} 词 · ${item.readAt ? "读过" : "未读"}` : `未缓存 · 点击获取正文`}{item.publishedAt ? ` · ${item.publishedAt}` : ""}</small></div></a></article>;
      })}</div> : <EmptyState title="暂无外刊文章" detail="可点击右上角「刷新外刊」同步最新内容。" />}
    </section>}

    {tab === "classics" && <section className="classics-section">
      {!selectedBook ? <>
        <div className="section-heading"><h2>我的书架</h2><span className="text-xs text-muted-foreground">共 {books.length} 本</span><Button size="sm" disabled={busy} onClick={() => fileInput.current?.click()}>导入 EPUB</Button><input ref={fileInput} type="file" accept=".epub,application/epub+zip" hidden onChange={onFile} /></div>
        {books.length ? <div className="bookshelf-grid">{books.map(book => {
          const bookStat = bookStats(book);
          const isDone = bookStat.total > 0 && bookStat.completed >= bookStat.total;
          const nextChapter = nextChapterFor(book);
          const startTarget = nextChapter || book.resumeChapter || null;
          return <article key={book.id} className="book-card">
            <button type="button" className="book-cover-button" onClick={() => openBook(book)}><span className="book-cover" style={{ background: /^#[0-9a-f]{6}$/i.test(book.accentColor || "") ? book.accentColor : undefined }}>{book.cover ? <img src={book.cover} alt="" /> : <><strong>{book.title}</strong><small>{book.author}</small></>}</span></button>
            <button type="button" className="book-name-button" onClick={() => openBook(book)}><strong>{book.zhTitle || book.title}</strong>{book.zhTitle && <span>{book.title}</span>}<small>{bookMetaParts(book).join(" · ")}</small></button>
            <div className="book-progress"><Progress value={bookStat.total ? bookStat.completed / bookStat.total * 100 : 0} label={`${book.zhTitle || book.title}阅读进度`} /><span>{isBookStarted(book) ? `已读 ${bookStat.completed} / ${bookStat.total} 章` : "未开始"}</span></div>
            <div className="book-card-actions"><Button size="xs" disabled={busy} onClick={() => { if (startTarget) void openChapter(book, startTarget); else void openBook(book); }}>{resumeActionText(book, nextChapter, isDone)}</Button>{book.removable && <Button size="xs" variant="ghost" onClick={() => setDeleteBook(book)}>删除</Button>}</div>
          </article>;
        })}</div> : <EmptyState title="暂无经典名著" detail="导入自己的 EPUB 后会出现在书架。" />}
      </> : <>
        <button type="button" className="back-link" onClick={() => { setSelectedBookId(null); syncRoute(tab, topic, null); }}>← 返回书架</button>
        <div className="book-detail-head"><span className="book-cover large">{selectedBook.cover ? <img src={selectedBook.cover} alt="" /> : <><strong>{selectedBook.title}</strong><small>{selectedBook.author}</small></>}</span><div className="space-y-2"><h2>{selectedBook.zhTitle || selectedBook.title}{selectedBook.zhTitle && <small>{selectedBook.title}</small>}</h2><p className="book-author">{bookMetaParts(selectedBook).join(" · ")}</p>{selectedBook.description && <p>{selectedBook.description}</p>}<p className="text-xs text-muted-foreground">正文 {stats.total} 章{front.length ? ` · 前言 ${front.length} 节` : ""}{back.length ? ` · 附录 ${back.length} 节` : ""} · {selectedBook.wordCount || 0} 词</p><div className="flex flex-wrap gap-2">{resume && <Button size="sm" disabled={busy} onClick={() => void openChapter(selectedBook, resume)}>{resumeActionText(selectedBook, resume, stats.total > 0 && stats.completed >= stats.total)}</Button>}{selectedBook.sourceHash && <Button size="sm" variant="outline" onClick={() => void editStructure(selectedBook)}>目录与页码</Button>}{selectedBook.sourceHash && <Button size="sm" variant="outline" disabled={busy} onClick={() => void refreshMetadata(selectedBook)}>更新元信息</Button>}{selectedBook.removable && <Button size="sm" variant="ghost" onClick={() => setDeleteBook(selectedBook)}>删除本书</Button>}</div></div></div>
        {front.length > 0 && <details className="chapter-group" open={resume ? (resume.section || "body") === "frontmatter" : undefined}><summary>前言（{front.length} 节 · 共 {front.reduce((sum, chapter) => sum + (chapter.wordCount || 0), 0).toLocaleString("zh-CN")} 词）</summary>{front.map(chapter => <button type="button" key={chapter.chapterIndex} className="chapter-row" onClick={() => void openChapter(selectedBook, chapter)}><span>{chapter.displayTitle || chapter.title}<small>{chapter.wordCount || 0} 词{formatChapterPageLabel(chapter) ? ` · ${formatChapterPageLabel(chapter)}` : ""}</small></span><small>{chapter.completedAt ? "已读" : chapter.readAt ? "正在读" : "未读"} →</small></button>)}</details>}
        <div className="section-heading"><h2>正文目录</h2><span className="text-xs text-muted-foreground">已读 {stats.completed} / {stats.total} 章</span></div>
        <div className="chapter-list">{visibleBody.map(chapter => <button type="button" key={chapter.chapterIndex} className="chapter-row" onClick={() => void openChapter(selectedBook, chapter)}><span><b>{chapter.bodyIndex ? `${chapter.bodyIndex}. ` : ""}{chapter.displayTitle || chapter.title}</b><small>{chapter.wordCount || 0} 词{formatChapterPageLabel(chapter) ? ` · ${formatChapterPageLabel(chapter)}` : ""}</small></span><small className={chapter.completedAt ? "chapter-done" : ""}>{chapter.completedAt ? "已读" : chapter.readAt ? "正在读" : "未读"} →</small></button>)}</div>
        {body.length > CHAPTERS_PER_PAGE && <nav className="pagination" aria-label="章节目录分页"><Button size="xs" variant="outline" disabled={page <= 1} onClick={() => { setChapterPage(page - 1); chapterPages.current.set(selectedBook.id, page - 1); }}>上一页</Button>{chapterPageItems(page, totalPages).map((item, index) => item === "..." ? <i key={`gap-${index}`}>…</i> : <Button key={item} size="xs" variant={item === page ? "default" : "outline"} onClick={() => { setChapterPage(item); chapterPages.current.set(selectedBook.id, item); }}>{item}</Button>)}<Button size="xs" variant="outline" disabled={page >= totalPages} onClick={() => { setChapterPage(page + 1); chapterPages.current.set(selectedBook.id, page + 1); }}>下一页</Button>{resume && (resume.section || "body") === "body" && chapterPageFor(selectedBook) !== page && <Button size="xs" variant="ghost" onClick={() => { const target = chapterPageFor(selectedBook); setChapterPage(target); chapterPages.current.set(selectedBook.id, target); }}>定位当前章</Button>}</nav>}
        {back.length > 0 && <details className="chapter-group" open={resume ? (resume.section || "body") === "backmatter" : undefined}><summary>附录与后记（{back.length} 节）</summary>{back.map(chapter => <button type="button" key={chapter.chapterIndex} className="chapter-row" onClick={() => void openChapter(selectedBook, chapter)}><span>{chapter.displayTitle || chapter.title}<small>{chapter.wordCount || 0} 词{formatChapterPageLabel(chapter) ? ` · ${formatChapterPageLabel(chapter)}` : ""}</small></span><small>{chapter.completedAt ? "已读" : chapter.readAt ? "正在读" : "未读"} →</small></button>)}</details>}
      </>}
    </section>}

    {tab === "mine" && <section className="space-y-5">
      <form className="import-panel" onSubmit={submitArticle}><div className="section-heading"><h2>粘贴文章</h2><span className="text-xs text-muted-foreground">{engineHint} · <a className="text-link" href={legacyUrl("/settings/services#translation")}>更换</a></span></div><input value={title} maxLength={120} onChange={event => setTitle(event.target.value)} placeholder="标题（可不填）" aria-label="文章标题" /><textarea rows={9} value={text} onChange={event => setText(event.target.value)} placeholder="在这里粘贴英文文章。段落之间空一行或换行即可。" aria-label="英文文章" spellCheck={false} /><div className="form-footer"><span className="text-xs text-muted-foreground">{(text.match(/[A-Za-z][A-Za-z'’-]*/g) || []).length} 词</span><Button type="submit" disabled={busy}>{busy ? "处理中…" : "开始精读 →"}</Button></div></form>
      <div className="section-heading"><h2>我的文章</h2><span className="text-xs text-muted-foreground">{articles.length ? `${articles.length} 篇` : ""}</span></div>
      {articles.length ? <div className="article-list">{articles.map(article => <article className="article-item" key={article.id}><a href={legacyUrl(`/reading/${encodeURIComponent(article.id)}`)}><strong>{article.title}{article.ai && <Badge tone="info">AI 写的</Badge>}</strong><p>{article.preview}</p><small>{article.wordCount} 词 · {article.sentenceCount} 句 · {article.translator === "local" ? "本地翻译" : article.translatorModel || "API 翻译"} · {new Date(article.created * 1000).toLocaleDateString("zh-CN")}</small></a><Button size="xs" variant="ghost" onClick={() => setDeleteArticle(article)}>删除</Button></article>)}</div> : <EmptyState title="还没有自己的文章" detail="粘贴一篇英文文章开始精读。" />}
    </section>}

    <ConfirmDialog open={!!deleteBook} title={`确定删除《${deleteBook?.zhTitle || deleteBook?.title || ""}》吗？`} description="将移除本书章节与阅读进度，已收藏的词句会保留。" confirmLabel="删除" danger busy={busy} onConfirm={removeBook} onOpenChange={open => !open && setDeleteBook(null)} />
    <ConfirmDialog open={!!deleteArticle} title="确定删除这篇文章吗？" description="已收藏的词句会保留。" confirmLabel="删除" danger busy={busy} onConfirm={removeArticle} onOpenChange={open => !open && setDeleteArticle(null)} />
    <ConfirmDialog open={!!overwriteFile} title="这本书已在书架中，要重新覆盖导入吗？" description="将保留阅读进度和已翻译句子。" confirmLabel="覆盖导入" busy={busy} onConfirm={() => { const file = overwriteFile; setOverwriteFile(null); if (file) void importEpub(file, true); }} onOpenChange={open => !open && setOverwriteFile(null)} />

    <Dialog open={!!structureBook} onOpenChange={open => !open && setStructureBook(null)}><DialogContent className="wide-dialog">
      <DialogTitle>目录与页码</DialogTitle>
      <DialogDescription>点击任意行的「设为正文第 1 章」可将其上方内容一键归入前言；页码留空将按前后锚点与词数推算。</DialogDescription>
      <div className="structure-toolbar">
        <label>正文起始页<input type="number" min={1} value={bodyStartPage} onChange={event => setBodyStartPage(Number(event.target.value))} /></label>
        <label>词/页<input type="number" min={50} max={2000} step={10} value={wordsPerPage} onChange={event => setWordsPerPage(Number(event.target.value))} /></label>
        <span>前言 {structureCounts.frontmatter} · 正文 {structureCounts.body} · 附录 {structureCounts.backmatter} · 隐藏 {structureCounts.hidden} · 正文 {bodyWords.toLocaleString("zh-CN")} 词 · 约 {Math.max(1, Math.ceil(bodyWords / Math.max(50, wordsPerPage || 250)))} 页，从第 {bodyStartPageNumber} 页起</span>
        <Button size="xs" variant="outline" disabled={busy} onClick={() => void resetStructure()}>恢复自动识别</Button>
      </div>
      <div className="structure-table">
        <div className="structure-head"><span>章</span><span>标题</span><span>分区</span><span>起始页</span></div>
        {structurePreview.map((chapter, index) => <div className="structure-row" key={chapter.chapterIndex}>
          <span>{chapter.chapterIndex}</span>
          <input value={chapter.customTitle} placeholder={chapter.title} title={chapter.preview || chapter.title} onChange={event => setStructureDraft(draft => draft.map((item, position) => position === index ? { ...item, customTitle: event.target.value } : item))} />
          <span className="structure-section"><select value={chapter.section} onChange={event => setStructureDraft(draft => draft.map((item, position) => position === index ? { ...item, section: event.target.value as Chapter["section"] } : item))}><option value="frontmatter">前言</option><option value="body">正文</option><option value="backmatter">附录</option><option value="hidden">隐藏</option></select><button type="button" className="text-link" onClick={() => setStructureDraft(draft => draft.map((item, position) => position < index && item.section !== "hidden" ? { ...item, section: "frontmatter" } : position === index ? { ...item, section: "body" } : position > index && item.section === "frontmatter" ? { ...item, section: "body" } : item))}>设为正文第 1 章</button><small>{chapter.wordCount.toLocaleString("zh-CN")} 词{chapter.bodyIndex ? ` · 正文第 ${chapter.bodyIndex} 章` : ""}</small></span>
          <input value={chapter.customPageStart} placeholder={chapter.estimatedPage || "自动"} title={chapter.estimatedPage ? `预计起始：${chapter.estimatedPage}` : ""} onChange={event => setStructureDraft(draft => draft.map((item, position) => position === index ? { ...item, customPageStart: event.target.value } : item))} />
        </div>)}
      </div>
      <DialogFooter><DialogClose asChild><Button variant="outline" size="sm">取消</Button></DialogClose><Button size="sm" disabled={busy} onClick={saveStructure}>保存配置</Button></DialogFooter>
    </DialogContent></Dialog>

    <Dialog open={!!metaBook} onOpenChange={open => !open && setMetaBook(null)}><DialogContent className="wide-dialog"><DialogTitle>选择匹配的书籍元信息</DialogTitle><DialogDescription>{metaStatus}</DialogDescription><form className="metadata-search" onSubmit={event => { event.preventDefault(); void searchMetadata(); }}><input type="search" value={candidateQuery} onChange={event => setCandidateQuery(event.target.value)} placeholder="输入英文书名重新搜索…" aria-label="按书名搜索" /><Button type="submit" size="sm" disabled={busy}>搜索</Button></form><div className="metadata-list">{candidates.map((candidate, index) => <div className="metadata-item" key={`${candidate.provider}-${candidate.title}-${index}`}><div><strong>{candidate.title}</strong><small>{[candidate.authors?.join(", "), candidate.firstPublishedYear ? `${candidate.firstPublishedYear} 年首版` : candidate.editionDate ? `出版 ${candidate.editionDate}` : "", candidate.publisher, candidate.languages?.length ? candidate.languages.map(code => langNames[code] || code.toUpperCase()).join("/") : ""].filter(Boolean).join(" · ")}</small><Badge>{providerNames[candidate.provider] || candidate.provider}</Badge></div><Button size="xs" disabled={busy} onClick={() => void applyMetadata(candidate)}>选择</Button></div>)}</div><DialogFooter><DialogClose asChild><Button variant="outline" size="sm">关闭</Button></DialogClose></DialogFooter></DialogContent></Dialog>
  </div>;
}
