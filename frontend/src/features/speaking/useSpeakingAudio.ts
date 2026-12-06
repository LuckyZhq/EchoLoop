import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { api, legacyUrl } from "@/lib/api";
import { systemSpeak } from "@/lib/legacy";
import { readPref } from "@/lib/preferences";

export function useSpeakingAudio() {
  const run = useRef(0);
  const element = useRef<HTMLAudioElement | null>(null);
  const url = useRef<string | null>(null);
  const frame = useRef(0);
  const speech = useRef(false);
  const downloadRequested = useRef(false);
  const [error, setError] = useState("");

  const stop = useCallback(() => {
    run.current++;
    cancelAnimationFrame(frame.current);
    const audio = element.current;
    element.current = null;
    if (audio) {
      audio.onloadedmetadata = audio.onended = audio.onerror = audio.ontimeupdate = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = null;
    if (speech.current) window.speechSynthesis?.cancel();
    speech.current = false;
  }, []);

  useLayoutEffect(() => {
    window.addEventListener("pagehide", stop);
    return () => { window.removeEventListener("pagehide", stop); stop(); };
  }, [stop]);

  const play = (source: string, token: number, start?: number, end?: number, fallback?: () => void) => {
    const audio = new Audio();
    element.current = audio;
    const valid = () => run.current === token && element.current === audio;
    const fail = () => {
      if (!valid()) return;
      stop();
      if (fallback) fallback();
      else setError("音频播放失败，请重试。");
    };
    const boundary = () => {
      if (!valid()) return;
      if (end !== undefined && audio.currentTime >= end) stop();
    };
    const watch = () => {
      boundary();
      if (valid() && !audio.paused) frame.current = requestAnimationFrame(watch);
    };
    const begin = () => {
      if (!valid()) return;
      if (start !== undefined) {
        try { audio.currentTime = start; } catch { fail(); return; }
      }
      void audio.play().then(() => { if (end !== undefined) watch(); }).catch(fail);
    };
    audio.onended = () => { if (valid()) stop(); };
    audio.onerror = fail;
    audio.ontimeupdate = boundary;
    audio.preload = "metadata";
    if (start !== undefined) audio.onloadedmetadata = begin;
    audio.src = source;
    if (start === undefined) begin();
  };

  const blob = (value: Blob) => {
    stop();
    setError("");
    url.current = URL.createObjectURL(value);
    play(url.current, run.current);
  };
  const clip = (path: string, start: number, end: number, text: string) => {
    stop();
    setError("");
    play(legacyUrl(path), run.current, start, end, () => void speak(text, 1));
  };
  const speak = async (text: string, rate = 0.95) => {
    stop();
    setError("");
    const token = run.current;
    const accent = readPref("voice");
    const fallback = () => {
      if (!("speechSynthesis" in window)) { setError("当前浏览器无法朗读。"); return; }
      speech.current = true;
      systemSpeak(text, rate);
    };
    if (readPref("ttsEngine") !== "neural" || !["us", "uk", "uk-male"].includes(accent)) {
      fallback();
      return;
    }
    const status = await api<{ status?: string }>("/api/tts/status").catch(() => null);
    if (run.current !== token) return;
    if (status?.status === "ready") {
      play(`/api/tts?${new URLSearchParams({ text, accent, speed: String(rate) })}`, token, undefined, undefined, fallback);
    } else {
      if (status?.status === "missing" && !downloadRequested.current) {
        downloadRequested.current = true;
        void api("/api/tts/download", { method: "POST" }).catch(() => { downloadRequested.current = false; });
      }
      fallback();
    }
  };

  return { stop, blob, clip, speak, error };
}
