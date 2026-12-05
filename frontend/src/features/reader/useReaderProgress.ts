import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

const STORE_PREFIX = "reader:last:";

export function readBookmark(id: string) {
  try {
    const value = JSON.parse(localStorage.getItem(STORE_PREFIX + id) || "null") as { sentence?: number } | null;
    return Number.isInteger(value?.sentence) ? value!.sentence! : null;
  } catch {
    return null;
  }
}

function writeBookmark(id: string, sentence: number) {
  try {
    localStorage.setItem(STORE_PREFIX + id, JSON.stringify({ sentence, at: Date.now() }));
  } catch {
    /* local storage may be disabled */
  }
}

export function useReaderProgress({
  id,
  bookId,
  chapterIndex,
  sentence,
  ready,
}: {
  id: string;
  bookId?: string;
  chapterIndex?: number;
  sentence: number;
  ready: boolean;
}) {
  const [bookProgress, setBookProgress] = useState<{
    last_chapter_index?: number;
    last_sentence_index?: number;
    completed_chapters?: number[];
  } | null>(null);
  const [initialSentence, setInitialSentence] = useState<number | null>(() => readBookmark(id));
  const timer = useRef<number | null>(null);
  const sentenceRef = useRef(sentence);
  sentenceRef.current = sentence;

  useEffect(() => {
    setInitialSentence(readBookmark(id));
    if (!bookId) return;
    let cancelled = false;
    void api<typeof bookProgress>(`/api/classics/${encodeURIComponent(bookId)}/progress`)
      .then(progress => {
        if (cancelled) return;
        setBookProgress(progress);
        if (!progress) return;
        if (progress.last_chapter_index === chapterIndex && Number.isInteger(progress.last_sentence_index)) {
          setInitialSentence(progress.last_sentence_index ?? 0);
        }
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [id, bookId, chapterIndex]);

  useEffect(() => {
    if (!ready) return;
    void api(`/api/reading/${encodeURIComponent(id)}/progress`, {
      method: "POST",
      body: JSON.stringify({ completed: false }),
    }).catch(() => {});
  }, [id, ready]);

  useEffect(() => {
    if (!ready) return;
    writeBookmark(id, sentence);
    if (!bookId || chapterIndex === undefined) return;
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      void api(`/api/classics/${encodeURIComponent(bookId)}/progress`, {
        method: "POST",
        body: JSON.stringify({
          last_chapter_index: chapterIndex,
          last_sentence_index: sentenceRef.current,
        }),
      }).catch(() => {});
    }, 1500);
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [id, bookId, chapterIndex, sentence, ready]);

  useEffect(() => {
    if (!bookId || chapterIndex === undefined) return;
    const beacon = () => {
      if (document.visibilityState !== "hidden" || !navigator.sendBeacon) return;
      navigator.sendBeacon(
        `/api/classics/${encodeURIComponent(bookId)}/progress`,
        new Blob([JSON.stringify({
          last_chapter_index: chapterIndex,
          last_sentence_index: sentenceRef.current,
        })], { type: "application/json" }),
      );
    };
    document.addEventListener("visibilitychange", beacon);
    return () => document.removeEventListener("visibilitychange", beacon);
  }, [bookId, chapterIndex]);

  const complete = useCallback(async () => {
    await api(`/api/reading/${encodeURIComponent(id)}/progress`, {
      method: "POST",
      body: JSON.stringify({ completed: true }),
    });
    if (bookId && chapterIndex !== undefined) {
      await api(`/api/classics/${encodeURIComponent(bookId)}/progress`, {
        method: "POST",
        body: JSON.stringify({ completed_chapter: chapterIndex }),
      });
      setBookProgress(current => current ? {
        ...current,
        completed_chapters: [...new Set([...(current.completed_chapters || []), chapterIndex])],
      } : current);
    }
  }, [id, bookId, chapterIndex]);

  return { initialSentence, bookProgress, complete };
}
