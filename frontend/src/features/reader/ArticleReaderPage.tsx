import { Component, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { Notice } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { Dialog, DialogClose, DialogContent, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { WordCard } from "@/features/dictionary/WordCard";
import { WordPopover } from "@/features/dictionary/WordPopover";
import { useDictionary } from "@/features/dictionary/useDictionary";
import type { Note, Source } from "@/features/dictionary/types";
import { lessonCue, type Lesson } from "@/features/sentences/LessonContent";
import type { Rule } from "@/features/knowledge/ConnectedLine";
import { api } from "@/lib/api";
import { subscribeJob, type JobState } from "@/lib/jobs";
import { ReaderHeader } from "./components/ReaderHeader";
import { ReaderToolbar } from "./components/ReaderToolbar";
import { ReaderContent } from "./components/ReaderContent";
import { ReaderSidePanel } from "./components/ReaderSidePanel";
import { ChapterDrawer } from "./components/ChapterDrawer";
import { ChapterNav } from "./components/ChapterNav";
import { SelectionToolbar, type HighlightDraft, type SelectionToolbarHandle } from "./components/SelectionToolbar";
import { ReaderSummary } from "./components/ReaderSummary";
import { useReaderArticle, useReaderHighlights } from "./useReaderArticle";
import { useReaderProgress } from "./useReaderProgress";
import { useReaderPagination } from "./useReaderPagination";
import { useReaderPreferences } from "./useReaderPreferences";
import { useReaderActivity } from "./useReaderActivity";
import { useReaderSpeech } from "./useReaderSpeech";
import { useReaderChapters } from "./useReaderChapters";
import { useReaderShortcuts } from "./useReaderShortcuts";
import { useConnectedSpeech } from "./useConnectedSpeech";
import { analyzeReaderSentence, asLesson } from "./lessons";
import { normalizeUnit, visibleMarks, type ReaderProfile, pageForSentence, toDictionaryCue } from "./text";
import type { ReaderCue, ReaderHighlight, ReaderImage, ReaderPreferences, ReaderUnit } from "./types";
import "./reader.css";

class ReaderErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("Article reader failed", error);
  }

  render() {
    if (this.state.error) {
      return <div className="reader-page"><Notice kind="error">{this.state.error.message || "文章阅读器加载失败。"}</Notice></div>;
    }
    return this.props.children;
  }
}

export function ArticleReaderPage(props: { articleId: string; initialSentence?: number }) {
  return <ReaderErrorBoundary><ArticleReaderView {...props} /></ReaderErrorBoundary>;
}

function ArticleReaderView({ articleId, initialSentence }: { articleId: string; initialSentence?: number }) {
  const { unit: rawUnit, loading, error, reload } = useReaderArticle(articleId);
  const dictionary = useDictionary();
  const { preferences, update } = useReaderPreferences();
  const unit = useMemo(() => rawUnit ? normalizeUnit(rawUnit) : null, [rawUnit]);
  const cues = useMemo(() => unit?.cues || [], [unit]);
  const cueByIndex = useMemo(() => new Map(cues.map(cue => [cue.i, cue])), [cues]);
  const paperRef = useRef<HTMLElement>(null);
  const measureRef = useRef<HTMLDivElement>(null);
  const selectionRef = useRef<SelectionToolbarHandle>(null);
  const [selected, setSelected] = useState(0);
  const [notice, setNotice] = useState("");
  const [focusOpen, setFocusOpen] = useState(false);
  const [chapterOpen, setChapterOpen] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [lessonItem, setLessonItem] = useState<ReaderCue | null>(null);
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [lessonLoading, setLessonLoading] = useState(false);
  const [lessonError, setLessonError] = useState("");
  const [savedSentences, setSavedSentences] = useState<Map<string, string>>(new Map());
  const [retranslating, setRetranslating] = useState(false);
  const [retranslateConfirm, setRetranslateConfirm] = useState(false);
  const [languageNotice, setLanguageNotice] = useState<{ content: string; native: string } | null>(null);
  const [manualText, setManualText] = useState("");
  const [manualBusy, setManualBusy] = useState(false);
  const [manualProgress, setManualProgress] = useState("");
  const [fetchRetrying, setFetchRetrying] = useState(false);
  const [completed, setCompleted] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [speechRequests, setSpeechRequests] = useState<Set<number>>(() => new Set());
  const [lightbox, setLightbox] = useState<ReaderImage | null>(null);
  const [pop, setPop] = useState<{ anchor: HTMLElement; note: Note; cue: ReaderCue } | null>(null);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [restored, setRestored] = useState(false);
  const lessonRequest = useRef(0);
  const manualRun = useRef(0);
  const manualStop = useRef<(() => void) | null>(null);
  const alive = useRef(true);
  const revealFrame = useRef(0);
  const restoreStarted = useRef(false);
  const handledAnchor = useRef<number | null>(null);
  const pendingReveal = useRef<number | null>(null);
  const modeSwitchTarget = useRef<number | null>(null);
  const suppressScrollUntil = useRef(0);
  const retranslateStop = useRef<(() => void) | null>(null);
  const retranslateRun = useRef(0);

  const highlights = useReaderHighlights(articleId, cues.length);
  const profile = dictionary.profile as ReaderProfile;
  const marksFor = useCallback((cue: ReaderCue) => visibleMarks(cue, profile), [profile]);
  const marks = useMemo(() => cues.reduce((sum, cue) => sum + (preferences.marks ? marksFor(cue).length : 0), 0), [cues, marksFor, preferences.marks]);
  const focusWords = useMemo(() => {
    const seen = new Set<string>();
    const items: Array<{ key: string; note: NonNullable<ReaderCue["notes"]>[string]; cue: ReaderCue }> = [];
    for (const cue of cues) {
      for (const mark of marksFor(cue)) {
        const note = cue.notes?.[mark.key];
        if (!note || seen.has(mark.key)) continue;
        seen.add(mark.key);
        items.push({ key: mark.key, note, cue });
      }
    }
    return items;
  }, [cues, marksFor]);
  const source: Source = useMemo(() => ({ articleId, sentenceIndex: selected }), [articleId, selected]);
  const noImages = useMemo<ReaderImage[]>(() => [], []);
  const pagination = useReaderPagination({
    cues,
    images: unit?.images || noImages,
    paged: preferences.paged,
    bilingual: preferences.bilingual,
    textSize: preferences.textSize,
    paperRef,
    measureRef,
  });
  const progress = useReaderProgress({
    id: articleId,
    bookId: unit?.bookId,
    chapterIndex: unit?.chapterIndex,
    sentence: selected,
    ready: Boolean(unit) && (!preferences.paged || pagination.pages.length > 0),
    restored,
  });
  useReaderActivity(Boolean(unit) && cues.length > 0);
  const chapters = useReaderChapters(unit?.bookId);
  const completedChapters = useMemo(() => {
    const values = new Set(chapters.chapters.filter(chapter => chapter.completedAt).map(chapter => chapter.chapterIndex));
    progress.bookProgress?.completed_chapters?.forEach(index => values.add(index));
    if (completed && unit?.chapterIndex !== undefined) values.add(unit.chapterIndex);
    return [...values];
  }, [chapters.chapters, completed, progress.bookProgress?.completed_chapters, unit?.chapterIndex]);
  const activeCues = preferences.paged ? pagination.page?.cues || [] : cues;
  const requestedCues = useMemo(() => cues.filter(cue => speechRequests.has(cue.i)), [cues, speechRequests]);
  const speech = useConnectedSpeech(
    preferences.connectedSpeech ? activeCues : requestedCues,
    preferences.connectedSpeech || speechRequests.size > 0,
  );
  const requestConnectedSpeech = useCallback((index: number) => {
    setSpeechRequests(current => {
      if (current.has(index)) return current;
      return new Set(current).add(index);
    });
  }, []);
  const onSpeechSentence = useCallback((index: number) => {
    setSelected(index);
    pagination.anchor(index);
    if (preferences.paged) pagination.goToCue(index);
  }, [pagination.anchor, pagination.goToCue, preferences.paged]);
  const tts = useReaderSpeech(cues, onSpeechSentence);
  const onImage = useCallback((image: ReaderImage) => setLightbox(image), []);

  const revealCue = useCallback((index: number, behavior: ScrollBehavior = "auto") => {
    cancelAnimationFrame(revealFrame.current);
    const target = Math.max(0, Math.min(cues.length - 1, index));
    setSelected(target);
    pagination.anchor(target);
    if (preferences.paged) {
      modeSwitchTarget.current = target;
      pagination.goToCue(target);
    }
    suppressScrollUntil.current = performance.now() + (behavior === "smooth" ? 800 : 80);
    let attempts = 0;
    const reveal = () => {
      const node = document.getElementById(`s${target}`);
      if (node) {
        revealFrame.current = 0;
        node.scrollIntoView({ block: "center", behavior });
        return;
      }
      if (attempts++ < 40 && alive.current) revealFrame.current = requestAnimationFrame(reveal);
    };
    revealFrame.current = requestAnimationFrame(reveal);
  }, [cues.length, pagination.anchor, pagination.goToCue, preferences.paged]);

  const changePreferences = useCallback((patch: Partial<ReaderPreferences>) => {
    if (patch.paged !== undefined && patch.paged !== preferences.paged) {
      pagination.anchor(selected);
      pendingReveal.current = selected;
      modeSwitchTarget.current = selected;
    }
    update(patch);
  }, [pagination.anchor, preferences.paged, selected, update]);

  useEffect(() => {
    let local = false;
    try { local = localStorage.getItem(`readingCompleted:${articleId}`) === "1"; } catch { /* storage may be disabled */ }
    setCompleted(Boolean(unit?.completedAt) || local);
  }, [articleId, unit?.id, unit?.completedAt]);

  const markComplete = useCallback(async () => {
    if (completing) return;
    setCompleting(true);
    try {
      await progress.complete();
      setCompleted(true);
      try { localStorage.setItem(`readingCompleted:${articleId}`, "1"); } catch { /* storage may be disabled */ }
      setNotice(unit?.bookId ? "已标记本章读完。" : "已标记本篇读完。");
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setCompleting(false);
    }
  }, [articleId, completing, progress.complete, unit?.bookId]);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      cancelAnimationFrame(revealFrame.current);
      manualStop.current?.();
    };
  }, []);
  useEffect(() => () => {
    retranslateRun.current += 1;
    retranslateStop.current?.();
    retranslateStop.current = null;
  }, []);

  const retryFetch = useCallback(async () => {
    if (fetchRetrying) return;
    setFetchRetrying(true);
    try {
      if (unit?.section === "periodical") {
        await api(`/api/periodicals/${encodeURIComponent(articleId)}/retry`, { method: "POST", body: "{}" });
      }
      await reload();
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setFetchRetrying(false);
    }
  }, [articleId, fetchRetrying, reload, unit?.section]);

  const submitManual = useCallback(async (event: FormEvent) => {
    event.preventDefault();
    const content = manualText.trim();
    if (!content || manualBusy) return;
    const run = ++manualRun.current;
    setManualBusy(true);
    setManualProgress("");
    try {
      if (unit?.section === "periodical") {
        await api(`/api/periodicals/${encodeURIComponent(articleId)}/manual_content`, {
          method: "POST",
          body: JSON.stringify({ content }),
        });
        if (!alive.current || manualRun.current !== run) return;
        setManualText("");
        await reload();
        return;
      }
      const created = await api<JobState>("/api/reading", {
        method: "POST",
        body: JSON.stringify({ title: unit?.title || "未命名文章", text: content }),
      });
      if (!alive.current || manualRun.current !== run) return;
      const done = await new Promise<JobState>((resolve, reject) => {
        manualStop.current?.();
        manualStop.current = subscribeJob(created.id, {
          onUpdate: current => {
            if (alive.current && manualRun.current === run) {
              setManualProgress(`${current.stageLabel || "正在处理"} ${Math.round(Number(current.percent) || 0)}%`);
            }
          },
          onDone: job => { manualStop.current = null; resolve(job); },
          onError: error => { manualStop.current = null; reject(error); },
        });
      });
      if (done.articleId && alive.current && manualRun.current === run) {
        location.hash = `#/reader/${encodeURIComponent(done.articleId)}`;
      }
    } catch (reason) {
      if (alive.current) setNotice(reason instanceof Error ? reason.message : String(reason));
    } finally {
      if (alive.current && manualRun.current === run) setManualBusy(false);
    }
  }, [articleId, manualBusy, manualText, reload, unit?.section, unit?.title]);

  useEffect(() => {
    const controller = new AbortController();
    setSavedSentences(new Map());
    void api<Array<{ id: string; text: string }>>("/api/sentences", { signal: controller.signal })
      .then(items => {
        if (!controller.signal.aborted) setSavedSentences(new Map(items.map(item => [item.text, item.id])));
      })
      .catch(() => {});
    return () => controller.abort();
  }, [articleId]);

  useEffect(() => {
    const content = unit?.lang;
    if (!content) {
      setLanguageNotice(null);
      return;
    }
    const legacyLang = (code: string) => !code || code === "zh-TW" ? "zh-CN" : code;
    const controller = new AbortController();
    void api<{ native?: string; nativeOptions?: Record<string, string> }>("/api/language", { signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return;
        const native = result.native;
        if (!native || legacyLang(native) === legacyLang(content)) {
          setLanguageNotice(null);
          return;
        }
        setLanguageNotice({
          content: result.nativeOptions?.[content] || content,
          native: result.nativeOptions?.[native] || native,
        });
      })
      .catch(() => { if (!controller.signal.aborted) setLanguageNotice(null); });
    return () => controller.abort();
  }, [unit?.lang]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 3200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    cancelAnimationFrame(revealFrame.current);
    revealFrame.current = 0;
    manualRun.current += 1;
    manualStop.current?.();
    manualStop.current = null;
    setManualBusy(false);
    setManualProgress("");
    restoreStarted.current = false;
    handledAnchor.current = null;
    setRestored(false);
    setSelected(0);
  }, [articleId]);

  useEffect(() => {
    if (restoreStarted.current || !progress.initialReady || !pagination.pages.length || !cues.length) return;
    const target = initialSentence !== undefined ? initialSentence : progress.initialSentence;
    restoreStarted.current = true;
    handledAnchor.current = initialSentence ?? null;
    setRestored(true);
    if (target === null) {
      setSelected(0);
      pagination.anchor(cues[0].i);
      return;
    }
    revealCue(target, "auto");
  }, [cues, initialSentence, pagination.anchor, pagination.pages.length, progress.initialReady, progress.initialSentence, revealCue]);

  useEffect(() => {
    if (!restored || initialSentence === undefined || handledAnchor.current === initialSentence) return;
    handledAnchor.current = initialSentence;
    revealCue(initialSentence, "auto");
  }, [initialSentence, restored, revealCue]);

  useEffect(() => {
    const target = pendingReveal.current;
    if (target === null || !pagination.pages.length || !cues.length) return;
    pendingReveal.current = null;
    revealCue(target, "auto");
  }, [cues.length, pagination.pages.length, preferences.paged, revealCue]);

  useEffect(() => {
    if (!pagination.page) return;
    if (modeSwitchTarget.current !== null) {
      if (modeSwitchTarget.current >= pagination.page.start && modeSwitchTarget.current <= pagination.page.end) {
        modeSwitchTarget.current = null;
      }
      return;
    }
    if (selected < pagination.page.start || selected > pagination.page.end) {
      setSelected(pagination.page.start);
      pagination.anchor(pagination.page.start);
    }
  }, [pagination.anchor, pagination.page, selected]);

  useEffect(() => {
    if (preferences.paged) return;
    const onScroll = () => {
      const max = document.documentElement.scrollHeight - innerHeight;
      setScrollProgress(max > 0 ? Math.round((scrollY / max) * 100) : 0);
      if (performance.now() < suppressScrollUntil.current) return;
      const paper = paperRef.current;
      if (!paper) return;
      const sentences = paper.querySelectorAll<HTMLElement>(".reader-sentence[data-cue]");
      for (const sentence of sentences) {
        const rect = sentence.getBoundingClientRect();
        if (rect.bottom > 120) {
          const index = Number(sentence.dataset.cue);
          if (Number.isInteger(index)) {
            setSelected(value => value === index ? value : index);
            pagination.anchor(index);
          }
          break;
        }
      }
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [pagination.anchor, preferences.paged]);

  const toggleSentence = useCallback(async (cue: ReaderCue) => {
    const existing = savedSentences.get(cue.text);
    try {
      if (existing) {
        await api(`/api/sentences/${encodeURIComponent(existing)}`, { method: "DELETE" });
        setSavedSentences(current => {
          const next = new Map(current);
          next.delete(cue.text);
          return next;
        });
        setNotice("已取消收藏这句。");
      } else {
        const saved = await api<{ id: string }>("/api/sentences", {
          method: "POST",
          body: JSON.stringify({
            text: cue.text,
            zh: cue.zh || "",
            title: unit?.displayTitle || unit?.title || "",
            articleId,
            sentenceIndex: cue.i,
          }),
        });
        setSavedSentences(current => new Map(current).set(cue.text, saved.id));
        setNotice("已收入「金句摘录」。");
      }
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    }
  }, [articleId, savedSentences, unit]);

  const openLesson = useCallback(async (cue: ReaderCue, force = false) => {
    if (!unit) return;
    const token = ++lessonRequest.current;
    setLessonItem(cue);
    setFocusOpen(true);
    setLessonLoading(true);
    setLessonError("");
    if (!force) setLesson(null);
    try {
      const result = await analyzeReaderSentence({ unit, sentenceIndex: cue.i, text: cue.text, engine: preferences.engine, force });
      if (token === lessonRequest.current) setLesson(asLesson(result, cue.text, cue.zh));
    } catch (reason) {
      if (token === lessonRequest.current) setLessonError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      if (token === lessonRequest.current) setLessonLoading(false);
    }
  }, [preferences.engine, unit]);

  useEffect(() => {
    if (lessonItem) void openLesson(lessonItem, true);
  }, [preferences.engine]);

  const openWord = useCallback(async (anchor: HTMLElement, word: string, cue: ReaderCue) => {
    try {
      const note = await dictionary.lookup(word);
      if (note) setPop({ anchor, note, cue });
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    }
  }, [dictionary]);

  const openNote = useCallback((anchor: HTMLElement, note: Note, cue: ReaderCue) => {
    setPop({ anchor, note, cue });
  }, []);

  const toggleExpression = useCallback(async (phrase: string, explanation: string) => {
    if (!lessonItem) return;
    const cue = lessonCue(lessonItem.text, lessonItem.zh || "", lesson, lessonItem.i);
    const note = cue.notes?.[`p:${phrase}`] || { type: "phrase" as const, en: phrase, zh: explanation };
    try {
      await dictionary.toggleSaved(note as Note, cue, { articleId, sentenceIndex: lessonItem.i });
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    }
  }, [articleId, dictionary, lesson, lessonItem]);

  const saveSummaryWord = useCallback(async (word: { en?: string; zh?: string; phonetic?: string; sentenceIndex?: number }) => {
    if (!word.en) throw new Error("缺少单词内容");
    const cue = word.sentenceIndex === undefined ? undefined : cueByIndex.get(word.sentenceIndex);
    if (!cue) throw new Error("找不到该词所在句");
    await dictionary.toggleSaved(
      { type: "word", en: word.en, zh: word.zh, phonetic: word.phonetic },
      toDictionaryCue(cue),
      { articleId, sentenceIndex: cue.i },
    );
  }, [articleId, cueByIndex, dictionary]);

  const copySentence = useCallback(async (cue: ReaderCue) => {
    try {
      await navigator.clipboard.writeText(cue.zh ? `${cue.text}\n${cue.zh}` : cue.text);
      setNotice("已复制句子。");
    } catch {
      setNotice("复制失败。");
    }
  }, []);

  const saveHighlights = useCallback(async (drafts: HighlightDraft[], color: string, note: string) => {
    for (const [index, draft] of drafts.entries()) {
      await highlights.save({
        cueIndex: draft.cueIndex,
        start: draft.start,
        end: draft.end,
        text: draft.text,
        color,
        note: index === 0 ? note : "",
      });
    }
  }, [highlights]);

  const updateHighlight = useCallback(async (highlight: ReaderHighlight, patch: { color?: string; note?: string }) => {
    await highlights.save({ ...highlight, ...patch });
  }, [highlights]);

  const jumpToCue = useCallback((index: number) => {
    revealCue(index, "smooth");
  }, [revealCue]);

  const retranslate = useCallback(async () => {
    if (retranslating) return;
    const run = ++retranslateRun.current;
    retranslateStop.current?.();
    retranslateStop.current = null;
    tts.stop();
    setRetranslating(true);
    setNotice("已开始重新翻译，完成后会自动刷新。");
    try {
      const job = await api<{ id: string }>(`/api/reading/${encodeURIComponent(articleId)}/retranslate`, { method: "POST" });
      if (run !== retranslateRun.current) return;
      retranslateStop.current = subscribeJob(job.id, {
        onDone: () => {
          if (run !== retranslateRun.current) return;
          retranslateStop.current = null;
          setNotice("译文与标注已更新。");
          setRetranslating(false);
          setLesson(null);
          setLessonItem(null);
          void reload();
        },
        onError: reason => {
          if (run !== retranslateRun.current) return;
          retranslateStop.current = null;
          setNotice(reason.message || "重新翻译失败。");
          setRetranslating(false);
        },
      });
    } catch (reason) {
      if (run !== retranslateRun.current) return;
      setNotice(reason instanceof Error ? reason.message : String(reason));
      setRetranslating(false);
    }
  }, [articleId, reload, retranslating, tts]);

  const prev = useCallback(() => {
    if (preferences.paged) pagination.previous();
    else window.scrollBy({ top: -innerHeight * 0.82, behavior: "smooth" });
  }, [pagination.goToCue, preferences.paged]);
  const next = useCallback(() => {
    if (preferences.paged) pagination.next();
    else window.scrollBy({ top: innerHeight * 0.82, behavior: "smooth" });
  }, [pagination, preferences.paged]);
  useReaderShortcuts({
    onPrevious: prev,
    onNext: next,
    onMarks: () => update({ marks: !preferences.marks }),
    onBilingual: () => update({ bilingual: !preferences.bilingual }),
    onConnectedSpeech: () => update({ connectedSpeech: !preferences.connectedSpeech }),
    onClose: () => { setFocusOpen(false); setChapterOpen(false); setSummaryOpen(false); },
    onLesson: () => cues[selected] && void openLesson(cues[selected]),
  });

  const activeProgress = preferences.paged ? (pagination.pages.length ? Math.round(((pagination.pageIndex + 1) / pagination.pages.length) * 100) : 0) : scrollProgress;
  const selectedCue = cues[selected] || null;

  if (loading && !unit) return <div className="reader-page"><div className="reader-loading" role="status"><span /><span /><span /></div></div>;
  if (error && !unit) return <div className="reader-page"><Notice kind="error" retry={() => void reload()}>{error}</Notice></div>;
  if (!unit) return <div className="reader-page"><Notice kind="error" retry={() => void reload()}>文章不存在或已删除。</Notice></div>;
  const fetchFailed = unit.content_status === "failed" && !cues.length;

  const readingFont = (() => { try { return localStorage.getItem("readingFont") || "serif"; } catch { return "serif"; } })();
  const eyeCarePalette = (() => { try { return localStorage.getItem("eyeCarePalette") || "parchment"; } catch { return "parchment"; } })();
  return <div className={`reader-page${preferences.eyeCare ? " is-eyecare" : ""}`} data-reader-font={readingFont} data-reader-palette={eyeCarePalette} style={{ "--reader-scale": preferences.textSize } as CSSProperties}>
    <div className="reader-progress" aria-hidden="true"><div style={{ width: `${activeProgress}%` }} /></div>
    <ReaderHeader unit={unit} marks={marks} />
    <ReaderToolbar
      preferences={preferences}
      focusOpen={focusOpen}
      speaking={tts.speaking}
      chapterAvailable={Boolean(unit.bookId)}
      retranslating={retranslating}
        onChange={changePreferences}
      onFocus={() => setFocusOpen(value => !value)}
      onChapter={() => setChapterOpen(true)}
      onSpeak={() => tts.start(preferences.paged ? pagination.page?.start || selected : selected)}
      onStop={tts.stop}
      onRetranslate={() => setRetranslateConfirm(true)}
      onSummary={() => setSummaryOpen(true)}
    />
    {notice && <p className="reader-notice" role="status">{notice}</p>}
    {languageNotice && <div className="reader-notice reader-lang-notice" role="status">
      <span>译文语言：<b>{languageNotice.content}</b> · 你的母语：<b>{languageNotice.native}</b></span>
      <button type="button" onClick={() => setRetranslateConfirm(true)}>↻ 重新翻译</button>
    </div>}
    {unit.content_status === "failed" && <Notice kind="error" retry={() => void (fetchFailed ? retryFetch() : reload())}>{unit.error_reason || "文章处理失败，可以重试。"}</Notice>}
    {fetchFailed && <form className="reader-recovery-form" onSubmit={submitManual}>
      <label htmlFor="readerManualText">{unit.section === "periodical" ? "也可以粘贴本篇原文" : "也可以粘贴原文，创建手动文章"}</label>
      <textarea id="readerManualText" rows={7} required value={manualText} disabled={manualBusy} onChange={event => setManualText(event.target.value)} />
      <div><button type="submit" disabled={manualBusy || !manualText.trim()}>{manualBusy ? "处理中…" : "开始精读"}</button>{manualProgress && <span role="status">{manualProgress}</span>}</div>
    </form>}
    {unit.content_status === "meta_only" && <p className="reader-enriching" role="status">正在后台获取正文与图片…</p>}
    {!preferences.paged && selectedCue && <div className="reader-scroll-top"><button type="button" onClick={() => jumpToCue(selectedCue.i)}>回到当前句</button></div>}
    <div className="reader-layout">
      <div className="reader-main">
        <ReaderContent
          unit={unit}
          cues={cues}
          page={pagination.page}
          pages={pagination.pages}
          pageIndex={pagination.pageIndex}
          paged={preferences.paged}
          bilingual={preferences.bilingual}
          marksOn={preferences.marks}
          marksFor={marksFor}
          highlights={highlights.highlights}
          dictionary={dictionary}
          source={source}
          selected={selected}
          savedSentences={new Set(savedSentences.keys())}
          connectedSpeechOn={preferences.connectedSpeech}
          connectedSpeechData={speech.data}
          connectedSpeechPayload={speech.payload}
          paperRef={paperRef}
          measureRef={measureRef}
          onSelect={cue => setSelected(cue.i)}
          onWord={(anchor, word, cue) => void openWord(anchor, word, cue)}
          onNote={openNote}
          onHighlight={(highlight, anchor) => selectionRef.current?.edit(highlight, anchor)}
          onLesson={cue => void openLesson(cue)}
          onSpeak={cue => tts.speakOne(cue.i)}
          onCopy={cue => void copySentence(cue)}
          onToggleSentence={cue => void toggleSentence(cue)}
          onConnectedSpeech={cue => requestConnectedSpeech(cue.i)}
          onRule={(rule: Rule) => { location.hash = `#/knowledge?rule=${encodeURIComponent(rule.id)}`; }}
          onLayoutChange={pagination.repaginate}
          onPage={pagination.goToPage}
          onPrevious={pagination.previous}
          onNext={pagination.next}
          onImage={onImage}
          onComplete={() => { void markComplete(); }}
          onSummary={() => setSummaryOpen(true)}
          completed={completed}
        />
        {unit.bookId && (!preferences.paged || pagination.pageIndex >= pagination.pages.length - 1) && chapters.chapters.length > 0 && <ChapterNav
          chapters={chapters.chapters}
          current={unit.chapterIndex}
          completed={completed}
          busy={chapters.busy}
          onOpen={chapter => void chapters.open(chapter)}
          onComplete={() => { void markComplete(); }}
        />}
      </div>
      <ReaderSidePanel
        open={focusOpen}
        cue={lessonItem}
        cues={cues}
        selected={selected}
        lesson={lesson}
        loading={lessonLoading}
        error={lessonError}
        engine={preferences.engine}
        saved={dictionary.saved}
        focusWords={focusWords}
        highlights={highlights.highlights}
        onClose={() => setFocusOpen(false)}
        onSelect={cue => { jumpToCue(cue.i); void openLesson(cue); }}
        onJump={jumpToCue}
        onDeleteHighlight={id => void highlights.remove(id)}
        onEngine={engine => update({ engine })}
        onRetry={() => lessonItem && void openLesson(lessonItem, true)}
        onWord={(note, anchor) => lessonItem && openNote(anchor, note, lessonItem)}
        onToggleExpression={(phrase, explanation) => void toggleExpression(phrase, explanation)}
      />
    </div>
    <SelectionToolbar
      ref={selectionRef}
      containerRef={paperRef}
      enabled={preferences.marks}
      onSave={saveHighlights}
      onUpdate={updateHighlight}
      onDelete={highlight => highlights.remove(highlight.id)}
      onNotice={setNotice}
    />
    {pop && <WordPopover anchor={pop.anchor} onClose={() => setPop(null)}><WordCard note={pop.note} cue={toDictionaryCue(pop.cue)} source={{ articleId, sentenceIndex: pop.cue.i }} wordIndex={undefined} dictionary={dictionary} onClose={() => setPop(null)} onNotice={setNotice} /></WordPopover>}
    <ChapterDrawer
      open={chapterOpen}
      chapters={chapters.chapters}
      current={unit.chapterIndex}
      loading={chapters.loading}
      busy={chapters.busy}
      error={chapters.error}
      completedChapters={completedChapters}
      onOpen={chapter => { setChapterOpen(false); void chapters.open(chapter); }}
      onClose={() => setChapterOpen(false)}
    />
    <ReaderSummary open={summaryOpen} articleId={articleId} completed={completed} completing={completing} onClose={() => setSummaryOpen(false)} onComplete={markComplete} onJump={index => { setSummaryOpen(false); jumpToCue(index); }} onSaveWord={saveSummaryWord} />
    <ConfirmDialog
      open={retranslateConfirm}
      title="重新翻译这篇文章？"
      description="会重新调用翻译服务并覆盖现有译文与标注，可能需要一些时间和 API 用量。"
      confirmLabel="开始重译"
      busy={retranslating}
      onOpenChange={setRetranslateConfirm}
      onConfirm={() => { setRetranslateConfirm(false); void retranslate(); }}
    />
    <Dialog open={Boolean(lightbox)} onOpenChange={value => { if (!value) setLightbox(null); }}>
      <DialogContent>
        <DialogTitle>{lightbox?.caption || "文章图片"}</DialogTitle>
        {lightbox && <img className="reader-lightbox-image" src={lightbox.url || lightbox.local_path} alt={lightbox.caption || ""} />}
        <DialogFooter><DialogClose asChild><Button variant="outline">关闭</Button></DialogClose></DialogFooter>
      </DialogContent>
    </Dialog>
  </div>;
}
