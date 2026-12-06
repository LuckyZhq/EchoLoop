import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

const STORE_PREFIX = "reader:last:";
const SESSION = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
const sequences = new Map<string, number>();

function nextSequence(bookId: string) {
  const value = (sequences.get(bookId) ?? 0) + 1;
  sequences.set(bookId, value);
  return value;
}

export function readBookmark(id: string) {
  return readBookmarkState(id).sentence;
}

function readBookmarkState(id: string) {
  try {
    const value = JSON.parse(localStorage.getItem(STORE_PREFIX + id) || "null") as { sentence?: number; at?: number } | null;
    return {
      sentence: typeof value?.sentence === "number" && Number.isInteger(value.sentence) ? value.sentence : null,
      at: typeof value?.at === "number" ? value.at : null,
    };
  } catch {
    return { sentence: null, at: null };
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
  restored,
}: {
  id: string;
  bookId?: string;
  chapterIndex?: number;
  sentence: number;
  ready: boolean;
  restored: boolean;
}) {
  const [bookProgress, setBookProgress] = useState<{
    last_chapter_index?: number;
    last_sentence_index?: number;
    completed_chapters?: number[];
    updated_at?: string;
  } | null>(null);
  const scope = `${bookId ?? ""}|${chapterIndex ?? ""}`;
  const [initial, setInitial] = useState<{ id: string; scope: string; ready: boolean; sentence: number | null }>(
    () => ({ id, scope, ready: !bookId || chapterIndex === undefined, sentence: readBookmark(id) }),
  );
  const timer = useRef<number | null>(null);
  const pending = useRef<{ bookId: string; chapterIndex: number; sentence: number } | null>(null);
  const initialReady = initial.id === id && initial.scope === scope && initial.ready;
  const initialSentence = initial.id === id ? initial.sentence : null;

  const flush = useCallback((leaving: boolean) => {
    const value = pending.current;
    if (!value) return;
    pending.current = null;
    if (timer.current) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
    const url = `/api/classics/${encodeURIComponent(value.bookId)}/progress`;
    const body = JSON.stringify({
      last_chapter_index: value.chapterIndex,
      last_sentence_index: value.sentence,
      client_session: SESSION,
      client_seq: nextSequence(value.bookId),
    });
    if (leaving && navigator.sendBeacon) {
      if (navigator.sendBeacon(url, new Blob([body], { type: "application/json" }))) return;
    }
    if (leaving) {
      void fetch(url, {
        method: "POST",
        body,
        headers: { "Content-Type": "application/json", "X-EchoLoop-UI": "zh-CN" },
        keepalive: true,
      }).catch(() => {});
      return;
    }
    void api(url, { method: "POST", body }).catch(() => {});
  }, []);

  const lastScope = useRef(`${id}|${scope}`);
  useEffect(() => {
    const next = `${id}|${scope}`;
    if (lastScope.current !== next) {
      lastScope.current = next;
      flush(false);
    }
  }, [flush, id, scope]);

  useEffect(() => {
    const local = readBookmarkState(id);
    if (!bookId || chapterIndex === undefined) {
      setInitial({ id, scope, ready: true, sentence: local.sentence });
      return;
    }
    let cancelled = false;
    setInitial({ id, scope, ready: false, sentence: local.sentence });
    void api<typeof bookProgress>(`/api/classics/${encodeURIComponent(bookId)}/progress`)
      .then(progress => {
        if (cancelled) return;
        setBookProgress(progress);
        const sameChapter = progress?.last_chapter_index === chapterIndex;
        const serverSentence = progress?.last_sentence_index;
        const serverAt = Date.parse(progress?.updated_at || "");
        const serverWins = Number.isFinite(serverAt) && (local.at === null || serverAt >= local.at);
        const saved = sameChapter && typeof serverSentence === "number" && Number.isInteger(serverSentence)
          && (local.sentence === null || serverWins)
          ? serverSentence
          : local.sentence;
        setInitial({ id, scope, ready: true, sentence: saved });
      })
      .catch(() => {
        if (!cancelled) setInitial({ id, scope, ready: true, sentence: local.sentence });
      });
    return () => { cancelled = true; };
  }, [id, bookId, chapterIndex, scope]);

  useEffect(() => {
    if (!ready || !restored || !initialReady) return;
    void api(`/api/reading/${encodeURIComponent(id)}/progress`, {
      method: "POST",
      body: JSON.stringify({ completed: false }),
    }).catch(() => {});
  }, [id, initialReady, ready, restored]);

  useEffect(() => {
    if (!ready || !restored || !initialReady) return;
    writeBookmark(id, sentence);
    if (!bookId || chapterIndex === undefined) return;
    pending.current = { bookId, chapterIndex, sentence };
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      timer.current = null;
      flush(false);
    }, 1500);
  }, [bookId, chapterIndex, flush, id, initialReady, ready, restored, sentence]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "hidden") flush(true);
    };
    const onPageHide = () => flush(true);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onPageHide);
      flush(true);
    };
  }, [flush]);

  const complete = useCallback(async () => {
    await api(`/api/reading/${encodeURIComponent(id)}/progress`, {
      method: "POST",
      body: JSON.stringify({ completed: true }),
    });
    if (bookId && chapterIndex !== undefined) {
      await api(`/api/classics/${encodeURIComponent(bookId)}/progress`, {
        method: "POST",
        body: JSON.stringify({
          completed_chapter: chapterIndex,
          client_session: SESSION,
          client_seq: nextSequence(bookId),
        }),
      });
      setBookProgress(current => current ? {
        ...current,
        completed_chapters: [...new Set([...(current.completed_chapters || []), chapterIndex])],
      } : current);
    }
  }, [id, bookId, chapterIndex]);

  return { initialSentence, initialReady, bookProgress, complete };
}
