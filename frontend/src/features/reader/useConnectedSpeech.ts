import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { CSData, Payload } from "@/features/knowledge/ConnectedLine";
import type { ReaderCue } from "./types";

const cache = new Map<string, CSData>();

function options() {
  try {
    return {
      accent: localStorage.getItem("csAccent") || "en-US",
      style: localStorage.getItem("csStyle") || "natural",
      display_mode: localStorage.getItem("csDisplay") || "learner",
    };
  } catch {
    return { accent: "en-US", style: "natural", display_mode: "learner" };
  }
}

export function useConnectedSpeech(cues: ReaderCue[], enabled: boolean) {
  const [payload, setPayload] = useState<Payload | null>(null);
  const [data, setData] = useState<Record<number, CSData>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    if (!enabled) return;
    void api<Payload>("/api/connected-speech/pedagogy")
      .then(value => { if (!cancelled) setPayload(value); })
      .catch(reason => { if (!cancelled) setError(reason instanceof Error ? reason.message : String(reason)); });
    return () => { cancelled = true; };
  }, [enabled]);

  useEffect(() => {
    if (!enabled || !cues.length) return;
    const settings = options();
    const missing = cues.filter(cue => {
      const key = `${settings.accent}:${settings.style}:${settings.display_mode}:${cue.text}`;
      return !cache.has(key) && !data[cue.i];
    });
    if (!missing.length) return;
    let cancelled = false;
    void api<{ results: CSData[] }>("/api/connected-speech/annotate-batch", {
      method: "POST",
      body: JSON.stringify({
        sentences: missing.map(cue => cue.text),
        accent: settings.accent,
        style: settings.style,
        display_mode: settings.display_mode,
      }),
    }).then(result => {
      if (cancelled) return;
      const next: Record<number, CSData> = {};
      missing.forEach((cue, index) => {
        const item = result.results[index];
        if (!item) return;
        cache.set(`${settings.accent}:${settings.style}:${settings.display_mode}:${cue.text}`, item);
        next[cue.i] = item;
      });
      setData(current => ({ ...current, ...next }));
    }).catch(reason => {
      if (!cancelled) setError(reason instanceof Error ? reason.message : String(reason));
    });
    return () => { cancelled = true; };
  }, [cues, data, enabled]);

  const reset = useCallback(() => {
    setData({});
    setError("");
  }, []);

  return { payload, data, error, reset };
}
