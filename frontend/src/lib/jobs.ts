import { api } from "@/lib/api";

export interface JobState {
  id: string;
  stage?: string;
  stageIndex?: number;
  stages?: string[];
  percent?: number;
  progress?: number;
  message?: string;
  stageLabel?: string;
  error?: string;
  log?: string[];
  title?: string;
  url?: string;
  videoId?: string;
  articleId?: string;
  exists?: boolean;
  skipped?: boolean;
  translationFallbackReason?: string;
  [key: string]: unknown;
}

export function subscribeJob(jobId: string, options: {
  onUpdate?: (job: JobState) => void;
  onDone?: (job: JobState) => void;
  onError?: (error: Error) => void;
  pollInterval?: number;
} = {}) {
  const { onUpdate, onDone, onError, pollInterval = 800 } = options;
  const url = `/api/jobs/${encodeURIComponent(jobId)}`;
  let active = true;
  let source: EventSource | null = null;
  let timer = 0;
  let failures = 0;

  const stop = () => {
    active = false;
    window.clearTimeout(timer);
    source?.close();
    source = null;
  };
  const update = (job: JobState) => {
    if (!active) return;
    onUpdate?.(job);
    if (job.stage === "done") { stop(); onDone?.(job); }
    else if (job.stage === "error") { stop(); onError?.(new Error(job.error || "后台处理失败")); }
  };
  const poll = async () => {
    if (!active) return;
    try {
      const job = await api<JobState>(url);
      failures = 0;
      update(job);
      if (active) timer = window.setTimeout(poll, pollInterval);
    } catch {
      failures++;
      if (failures >= 12 && active) { stop(); onError?.(new Error("后台处理超时，可刷新页面重试")); }
      else if (active) timer = window.setTimeout(poll, Math.min(5000, pollInterval * failures));
    }
  };
  const fallback = () => {
    if (!active) return;
    source?.close();
    source = null;
    window.clearTimeout(timer);
    timer = window.setTimeout(poll, 250);
  };

  try {
    source = new EventSource(`${url}/stream`);
    const receive = (event: MessageEvent) => {
      try { update(JSON.parse(event.data) as JobState); } catch { /* keep stream alive */ }
    };
    source.onmessage = receive;
    source.addEventListener?.("update", receive);
    source.onerror = () => { if (source?.readyState === 2 || ++failures >= 2) fallback(); };
  } catch {
    fallback();
  }
  return stop;
}
