import { useLayoutEffect, useRef, useState } from "react";
import { api, post } from "@/lib/api";
import { subscribeJob, type JobState } from "@/lib/jobs";
import type { VideoData } from "./types";

export interface Language { native: string; nativeOptions?: Record<string, string> }
export const storedLanguage = (code?: string) => !code || code === "zh-TW" ? "zh-CN" : code;
export const languageName = (code: string, language?: Language) =>
  code === "zh-CN" ? "中文" : language?.nativeOptions?.[code] || code;

export function useVideoTranslation(id: string, language: Language | undefined, onData: (data: VideoData) => void) {
  const [prompt, setPrompt] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const operation = useRef<AbortController | null>(null);
  const stop = useRef<(() => void) | null>(null);
  useLayoutEffect(() => () => { operation.current?.abort(); stop.current?.(); }, []);

  async function ask() {
    if (operation.current || prompt) return;
    const controller = new AbortController();
    operation.current = controller;
    setStatus("");
    try {
      const lang = language ?? await api<Language>("/api/language", { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (lang.native === "en") setPrompt("改用英文释义，停止翻译字幕。");
      else {
        const settings = await api<{ engine: string; model: string }>("/api/settings", { signal: controller.signal });
        if (controller.signal.aborted) return;
        const target = languageName(storedLanguage(lang.native), lang);
        setPrompt(settings.engine === "api"
          ? `用 ${settings.model || "API 模型"} 翻译成${target}并生成短语对照。服务商按其价格计费。`
          : `用本地离线引擎翻译成${target}。首次使用该语言时会下载模型。`);
      }
    } catch (error) {
      if (!controller.signal.aborted) setStatus((error as Error).message);
    } finally {
      if (operation.current === controller) operation.current = null;
    }
  }

  async function start() {
    if (operation.current) return;
    const controller = new AbortController();
    operation.current = controller;
    setPrompt("");
    setBusy(true);
    setStatus("正在提交翻译…");
    const path = `/api/video/${encodeURIComponent(id)}`;
    const finish = (message: string) => {
      if (controller.signal.aborted) return;
      operation.current = null;
      stop.current = null;
      setBusy(false);
      setStatus(message);
    };
    try {
      const job = await post<JobState>(`${path}/retranslate`, {});
      if (controller.signal.aborted) return;
      stop.current = subscribeJob(job.id, {
        onUpdate: current => setStatus(current.stage === "queued" ? "排队中…" :
          `正在翻译 ${Math.round(current.percent ?? current.progress ?? 0)}%`),
        onError: error => finish(`重新翻译失败：${error.message}`),
        onDone: () => {
          void api<VideoData>(path, { signal: controller.signal }).then(data => {
            if (controller.signal.aborted) return;
            onData(data);
            finish("已重新翻译");
          }).catch(error => finish(`翻译完成，刷新字幕失败：${error.message}`));
        },
      });
    } catch (error) { finish(`重新翻译失败：${(error as Error).message}`); }
  }
  return { ask, start, prompt, busy, status, dismiss: () => setPrompt("") };
}
