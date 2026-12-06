import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { ReaderUnit } from "./types";

const terminal = new Set(["enriched", "failed"]);

export function useReaderArticle(id: string) {
  const [unit, setUnit] = useState<ReaderUnit | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [streamAttempt, setStreamAttempt] = useState(0);
  const request = useRef(0);
  const fetched = useRef("");
  const activeId = useRef(id);
  activeId.current = id;

  const load = useCallback(async (signal?: AbortSignal) => {
    const sequence = ++request.current;
    setLoading(true);
    setError("");
    try {
      const next = await api<ReaderUnit>(`/api/reading/${encodeURIComponent(id)}`, { signal });
      if (sequence !== request.current) return;
      setUnit(next);
    } catch (reason) {
      if (signal?.aborted || sequence !== request.current) return;
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      if (sequence === request.current) setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    const controller = new AbortController();
    setUnit(null);
    fetched.current = "";
    void load(controller.signal);
    return () => controller.abort();
  }, [id, load]);

  useEffect(() => {
    if (!unit || unit.section !== "periodical") return;
    const uncached = unit.contentCached === false || (unit.content_status === "meta_only" && !unit.sentences?.length);
    if (!uncached || fetched.current === id) return;
    fetched.current = id;
    void api<ReaderUnit>(`/api/periodicals/${encodeURIComponent(id)}/fetch`, { method: "POST", body: "{}" })
      .then(next => { if (activeId.current === id) setUnit(next); })
      .catch(reason => {
        if (activeId.current !== id) return;
        setUnit(current => current ? {
          ...current,
          content_status: "failed",
          error_reason: reason instanceof Error ? reason.message : String(reason),
        } : current);
      });
  }, [id, unit]);

  useEffect(() => {
    if (!unit) return;
    if (terminal.has(String(unit.content_status || "")) && !unit.images_pending) return;
    let active = true;
    let retry = 0;
    let source: EventSource | null = null;
    const reconnect = () => {
      if (!active) return;
      retry = window.setTimeout(() => {
        if (active) setStreamAttempt(value => value + 1);
      }, 3000);
    };
    try {
      source = new EventSource(`/api/reading/${encodeURIComponent(id)}/stream`);
    } catch {
      reconnect();
    }
    if (!source) return () => { active = false; window.clearTimeout(retry); };
    const onUpdate = (event: MessageEvent) => {
      try {
        const next = JSON.parse(event.data) as ReaderUnit;
        if (!next?.id && !next?.unit_id) return;
        setUnit(current => current ? { ...current, ...next } : next);
        const changed = next.content_status !== unit.content_status || Boolean(next.images_pending) !== Boolean(unit.images_pending);
        const terminalNow = terminal.has(String(next.content_status || "")) && !next.images_pending;
        if (terminalNow) {
          source?.close();
          void load();
        } else if (changed) {
          void load();
        }
      } catch {
        /* keep the stream alive through malformed frames */
      }
    };
    source.addEventListener("update", onUpdate as EventListener);
    source.addEventListener("unavailable", () => {
      source?.close();
      void load();
    }, { once: true });
    source.onerror = () => {
      source?.close();
      reconnect();
    };
    return () => {
      active = false;
      window.clearTimeout(retry);
      source?.close();
    };
  }, [id, load, streamAttempt, unit?.content_status, unit?.images_pending, unit?.id]);

  return { unit, loading, error, reload: load, setUnit };
}

export function useReaderHighlights(id: string, cueCount: number) {
  const [highlights, setHighlights] = useState<import("./types").ReaderHighlight[]>([]);
  const [error, setError] = useState("");
  const activeId = useRef(id);
  activeId.current = id;

  useEffect(() => {
    const controller = new AbortController();
    setHighlights([]);
    setError("");
    if (!cueCount) return () => controller.abort();
    void api<import("./types").ReaderHighlight[]>(`/api/reading/${encodeURIComponent(id)}/highlights`, { signal: controller.signal })
      .then(items => { if (!controller.signal.aborted) setHighlights(Array.isArray(items) ? items : []); })
      .catch(reason => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : String(reason));
      });
    return () => controller.abort();
  }, [id, cueCount]);

  const save = useCallback(async (payload: Partial<import("./types").ReaderHighlight>) => {
    const saved = await api<import("./types").ReaderHighlight>(`/api/reading/${encodeURIComponent(id)}/highlights`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (activeId.current !== id) return saved;
    setHighlights(items => {
      const index = items.findIndex(item => item.id === saved.id);
      return index >= 0 ? items.map(item => item.id === saved.id ? saved : item) : [...items, saved];
    });
    return saved;
  }, [id]);

  const remove = useCallback(async (highlightId: string) => {
    await api(`/api/reading/${encodeURIComponent(id)}/highlights/${encodeURIComponent(highlightId)}`, { method: "DELETE" });
    if (activeId.current !== id) return;
    setHighlights(items => items.filter(item => item.id !== highlightId));
  }, [id]);

  return { highlights, error, save, remove };
}
