import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { subscribeJob, type JobState } from "@/lib/jobs";
import type { ReaderChapter } from "./types";

export function useReaderChapters(bookId?: string) {
  const [chapters, setChapters] = useState<ReaderChapter[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const stopJob = useRef<(() => void) | null>(null);
  const opening = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    if (!bookId) {
      setChapters([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError("");
    void api<ReaderChapter[]>(`/api/classics/${encodeURIComponent(bookId)}/chapters`)
      .then(items => { if (!cancelled) setChapters(Array.isArray(items) ? items : []); })
      .catch(reason => { if (!cancelled) setError(reason instanceof Error ? reason.message : String(reason)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [bookId]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; stopJob.current?.(); };
  }, []);

  const open = useCallback(async (chapter: ReaderChapter) => {
    if (opening.current) return;
    const navigate = (articleId: string) => {
      location.hash = `#/reader/${encodeURIComponent(articleId)}?chapter=${chapter.chapterIndex}`;
    };
    if (chapter.articleId) {
      navigate(chapter.articleId);
      return;
    }
    if (!bookId) return;
    opening.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api<{ articleId?: string; id?: string; job?: { id?: string } }>("/api/classics/open", {
        method: "POST",
        body: JSON.stringify({ bookId, chapterIndex: chapter.chapterIndex }),
      });
      const articleId = result.articleId || result.id;
      if (articleId) {
        navigate(articleId);
        return;
      }
      const jobId = result.job?.id;
      if (!jobId) throw new Error("无法打开该章节");
      await new Promise<void>((resolve, reject) => {
        stopJob.current = subscribeJob(jobId, {
          onDone: (job: JobState) => {
            const id = job.videoId || job.articleId;
            if (id) navigate(id);
            else reject(new Error("章节生成完成但未返回文章"));
            resolve();
          },
          onError: reject,
        });
      });
    } catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      stopJob.current = null;
      opening.current = false;
      if (mounted.current) setBusy(false);
    }
  }, [bookId]);

  return { chapters, loading, busy, error, open };
}
