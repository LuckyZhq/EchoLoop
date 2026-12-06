import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/page";
import { api, legacyUrl } from "@/lib/api";
import { pendingProgress } from "./usePlayerMedia";
import { PlayerSession } from "./PlayerSession";
import type { DictationRecords, VideoData } from "./types";
import type { Language } from "./useVideoTranslation";
import "./player.css";

export interface PlayerRoute { videoId: string; time?: number; dictate?: string }
export interface Loaded { video: VideoData; records: DictationRecords; resume: number; language?: Language }

function fallbackUrl({ videoId, time, dictate }: PlayerRoute) {
  const params = new URLSearchParams();
  if (time !== undefined) params.set("t", String(time));
  if (dictate) params.set("dictate", dictate);
  return legacyUrl(`/player/${encodeURIComponent(videoId)}${params.size ? `?${params}` : ""}`);
}

export function PlayerPage(props: PlayerRoute) {
  const { videoId } = props;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const id = encodeURIComponent(videoId);
    const restore = async () => {
      await pendingProgress(videoId);
      if (signal.aborted) return 0;
      const items = await api<{ id: string; lastWatchedTime?: number }[]>("/api/library", { signal });
      const time = items.find(video => video.id === videoId)?.lastWatchedTime;
      return typeof time === "number" && Number.isFinite(time) && time >= 0 ? time : 0;
    };
    void Promise.all([
      api<VideoData>(`/api/video/${id}`, { signal }),
      api<DictationRecords>(`/api/dictation/${id}`, { signal }).catch(() => ({})),
      restore().catch(() => 0),
      api<Language>("/api/language", { signal }).catch(() => undefined),
    ]).then(([video, records, resume, language]) => {
      if (!signal.aborted) setLoaded({ video, records, resume, language });
    }).catch(reason => {
      if (!signal.aborted) setError(reason.message === "not found" ? "找不到这个视频。" : reason.message);
    });
    return () => controller.abort();
  }, [videoId, attempt]);

  const retry = () => { setLoaded(null); setError(""); setAttempt(value => value + 1); };
  if (!loaded) return <section className="player-empty">
    <a href="#/listening" className="text-link">← 精听资料库</a>
    {error ? <Notice kind="error">{error} <Button size="xs" variant="outline" onClick={retry}>重试</Button></Notice>
      : <p role="status">正在加载视频…</p>}
    <a href={fallbackUrl(props)} className="text-link">使用旧版播放器</a>
  </section>;
  return <PlayerSession key={attempt} {...props} initial={loaded} retry={retry} legacyLink={fallbackUrl(props)} />;
}
