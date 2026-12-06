import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { CSData, Payload } from "@/features/knowledge/ConnectedLine";
import type { PlayerCue } from "./types";

export function usePlayerSpeech(cues: PlayerCue[], current: number, enabled: boolean, accent: string, style: string, display: string) {
  const cache = useRef(new Map<string, CSData>());
  const [payload, setPayload] = useState<Payload | null>(null);
  const [result, setResult] = useState<{ key: string; data?: CSData; error?: string }>();
  const prefix = JSON.stringify([accent, style, display]);
  const key = prefix + (cues[current]?.text || "");
  const keyRef = useRef(key);
  keyRef.current = key;

  useEffect(() => {
    if (!enabled || payload) return;
    const controller = new AbortController();
    void api<Payload>("/api/connected-speech/knowledge", { signal: controller.signal }).then(setPayload)
      .catch(error => { if (!controller.signal.aborted) setResult({ key: keyRef.current, error: error.message }); });
    return () => controller.abort();
  }, [enabled, payload]);

  useEffect(() => {
    if (!enabled || !cues[current]) return;
    const known = cache.current.get(key);
    if (known) setResult({ key, data: known });
    const missing = [...new Set(cues.slice(current, current + 6).map(cue => cue.text))]
      .filter(text => !cache.current.has(prefix + text));
    if (!missing.length) return;
    const controller = new AbortController();
    void api<{ results: CSData[] }>("/api/connected-speech/annotate-batch", {
      method: "POST", signal: controller.signal,
      body: JSON.stringify({ sentences: missing, accent, style, display_mode: display }),
    }).then(({ results }) => {
      if (controller.signal.aborted) return;
      missing.forEach((text, index) => { if (results[index]) cache.current.set(prefix + text, results[index]); });
      setResult({ key, data: cache.current.get(key) });
    }).catch(error => {
      if (!controller.signal.aborted) setResult(value => ({ key, data: value?.key === key ? value.data : known, error: error.message }));
    });
    return () => controller.abort();
  }, [cues, current, enabled, accent, style, display, key, prefix]);

  return { payload, data: enabled ? cache.current.get(key) ?? (result?.key === key ? result?.data : undefined) : undefined,
    error: enabled && result?.key === key ? result?.error : undefined };
}
