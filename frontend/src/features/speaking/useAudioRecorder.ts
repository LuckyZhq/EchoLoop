import { useCallback, useLayoutEffect, useRef, useState } from "react";

export type RecordingPhase = "idle" | "requesting" | "recording" | "stopping" | "recognizing" | "success" | "error";

interface Operation {
  controller: AbortController;
  stage: "requesting" | "recording" | "recognizing";
  stream?: MediaStream;
  media?: MediaRecorder;
  context?: AudioContext;
  frame?: number;
  timer?: number;
  stopWatchdog?: number;
  stop?: () => void;
}
const formats = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
const stopTracks = (stream?: MediaStream) => stream?.getTracks().forEach(track => track.stop());

function release(op: Operation) {
  if (op.frame !== undefined) cancelAnimationFrame(op.frame);
  window.clearTimeout(op.timer);
  window.clearTimeout(op.stopWatchdog);
  if (op.media) {
    op.media.onstop = op.media.ondataavailable = op.media.onerror = null;
    if (op.media.state !== "inactive") {
      try { op.media.stop(); } catch { /* tracks are released below */ }
    }
  }
  stopTracks(op.stream);
  if (op.context && op.context.state !== "closed") void op.context.close().catch(() => {});
  op.stream = op.media = op.context = undefined;
}

function microphoneError(error: unknown) {
  const { name, message } = error as Error;
  if (name === "NotAllowedError" || name === "SecurityError") return "浏览器没有麦克风权限。允许使用麦克风后再试。";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "没有找到可用的麦克风。";
  if (name === "NotReadableError" || name === "TrackStartError") return "无法读取麦克风，请检查是否被其他应用占用。";
  return message || "无法录音";
}

export function useAudioRecorder() {
  const [phase, setPhase] = useState<RecordingPhase>("idle");
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const current = useRef<Operation | null>(null);
  const meter = useRef<HTMLMeterElement>(null);
  const supported = window.isSecureContext && typeof navigator.mediaDevices?.getUserMedia === "function" &&
    typeof window.MediaRecorder === "function";

  const discard = useCallback(() => {
    const op = current.current;
    current.current = null;
    if (!op) return;
    op.controller.abort();
    release(op);
  }, []);

  const cancel = useCallback(() => {
    discard();
    setPhase("idle");
    setElapsed(0);
    setError("");
  }, [discard]);

  const stopWhenHidden = useCallback(() => {
    const op = current.current;
    if (!op || document.visibilityState !== "hidden" || (op.stage !== "requesting" && op.stage !== "recording")) return;
    discard();
    setPhase("error");
    setElapsed(0);
    setError("页面切到后台，录音已取消。请回到页面重新录制。");
  }, [discard]);

  useLayoutEffect(() => {
    window.addEventListener("pagehide", cancel);
    document.addEventListener("visibilitychange", stopWhenHidden);
    return () => {
      window.removeEventListener("pagehide", cancel);
      document.removeEventListener("visibilitychange", stopWhenHidden);
      discard();
    };
  }, [cancel, discard, stopWhenHidden]);

  const stop = () => {
    if (!current.current) return;
    if (current.current.stop) current.current.stop();
    else if (phase === "requesting") cancel();
  };

  const start = async (maxSeconds: number, receive: (blob: Blob, signal: AbortSignal) => Promise<void>) => {
    if (!supported || current.current) return;
    if (document.visibilityState === "hidden") {
      setPhase("error");
      setElapsed(0);
      setError("页面在后台，无法开始录音。请回到页面后再录。");
      return;
    }
    const controller = new AbortController();
    const op: Operation = { controller, stage: "requesting" };
    const { signal } = controller;
    current.current = op;
    setPhase("requesting");
    setError("");
    setElapsed(0);
    const failed = (reason: unknown) => {
      if (signal.aborted || current.current !== op) return;
      discard();
      setError(microphoneError(reason));
      setPhase("error");
    };
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      if (signal.aborted) { stopTracks(stream); return; }
      op.stream = stream;
      if (document.hidden) {
        discard();
        setPhase("error");
        setElapsed(0);
        setError("页面切到后台，录音已取消。请回到页面重新录制。");
        return;
      }
      const type = formats.find(format => MediaRecorder.isTypeSupported?.(format));
      const media = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      op.media = media;
      const parts: Blob[] = [];
      media.ondataavailable = event => { if (!signal.aborted && event.data.size) parts.push(event.data); };
      media.onerror = () => failed(new Error("录音失败，请检查麦克风后重试。"));
      media.onstop = async () => {
        if (signal.aborted) return;
        op.stage = "recognizing";
        const blob = new Blob(parts, { type: media.mimeType || type || "audio/webm" });
        op.stop = undefined;
        release(op);
        if (!blob.size) { failed(new Error("录音为空，请重新录制。")); return; }
        setPhase("recognizing");
        try {
          await receive(blob, signal);
          if (!signal.aborted && current.current === op) {
            current.current = null;
            setPhase("success");
          }
        } catch (reason) { failed(reason); }
      };
      op.stop = () => {
        if (signal.aborted || media.state === "inactive") return;
        setPhase("stopping");
        if (op.frame !== undefined) cancelAnimationFrame(op.frame);
        window.clearTimeout(op.timer);
        op.stopWatchdog = window.setTimeout(() => failed(new Error("录音未能正常结束，请重试。")), 2500);
        try { media.stop(); } catch (reason) { failed(reason); }
      };
      media.start(250);
      op.stage = "recording";
      const started = performance.now();
      const deadline = started + maxSeconds * 1000;
      op.timer = window.setTimeout(() => op.stop?.(), maxSeconds * 1000);
      setPhase("recording");

      let analyser: AnalyserNode | undefined;
      try {
        const AudioContextClass = window.AudioContext || (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (AudioContextClass) {
          op.context = new AudioContextClass();
          analyser = op.context.createAnalyser();
          analyser.fftSize = 1024;
          op.context.createMediaStreamSource(stream).connect(analyser);
          if (op.context.state === "suspended") void op.context.resume().catch(() => {});
        }
      } catch { /* recording still works if the level meter is unavailable */ }
      const values = new Float32Array(analyser?.fftSize ?? 0);
      let previousSecond = 0;
      const frame = () => {
        if (signal.aborted || media.state !== "recording") return;
        const now = performance.now();
        const second = Math.min(maxSeconds, Math.floor((now - started) / 1000));
        if (second !== previousSecond) { previousSecond = second; setElapsed(second); }
        if (analyser && meter.current) {
          analyser.getFloatTimeDomainData(values);
          const rms = Math.sqrt(values.reduce((total, value) => total + value * value, 0) / values.length);
          meter.current.value = Math.min(1, rms * 9);
        }
        if (now >= deadline) op.stop?.();
        else op.frame = requestAnimationFrame(frame);
      };
      op.frame = requestAnimationFrame(frame);
    } catch (reason) { failed(reason); }
  };

  return { phase, error, elapsed, meter, supported, start, stop, cancel };
}
