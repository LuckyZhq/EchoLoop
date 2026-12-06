import { useCallback, useEffect, useRef } from "react";

const IDLE_MS = 120_000;
const TICK_MS = 15_000;

function post(seconds: number, leaving: boolean) {
  const body = JSON.stringify({ kind: "read", seconds });
  if (leaving && navigator.sendBeacon) {
    if (navigator.sendBeacon("/api/activity", new Blob([body], { type: "application/json" }))) return;
  }
  void fetch("/api/activity", {
    method: "POST",
    body,
    headers: { "Content-Type": "application/json", "X-EchoLoop-UI": "zh-CN" },
    keepalive: leaving,
  }).catch(() => {});
}

export function useReaderActivity(enabled: boolean) {
  const pending = useRef(0);
  const lastTick = useRef(0);
  const lastActive = useRef(0);
  const visible = useRef(true);

  const flush = useCallback((leaving: boolean) => {
    const now = Date.now();
    if (visible.current) {
      const end = Math.min(now, lastActive.current + IDLE_MS);
      if (end > lastTick.current) pending.current += (end - lastTick.current) / 1000;
    }
    lastTick.current = now;
    const seconds = Math.min(120, Math.floor(pending.current));
    if (!seconds) return;
    pending.current -= seconds;
    post(seconds, leaving);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    const now = Date.now();
    pending.current = 0;
    lastTick.current = now;
    lastActive.current = now;
    visible.current = document.visibilityState !== "hidden";

    const touch = () => { lastActive.current = Date.now(); };
    const timer = window.setInterval(() => flush(false), TICK_MS);
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        flush(true);
        visible.current = false;
      } else {
        visible.current = true;
        lastTick.current = Date.now();
        lastActive.current = Date.now();
      }
    };
    const onPageHide = () => {
      flush(true);
      visible.current = false;
    };
    window.addEventListener("pointerdown", touch, { passive: true });
    window.addEventListener("keydown", touch);
    window.addEventListener("wheel", touch, { passive: true });
    window.addEventListener("touchstart", touch, { passive: true });
    window.addEventListener("scroll", touch, { passive: true });
    window.addEventListener("pagehide", onPageHide);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("pointerdown", touch);
      window.removeEventListener("keydown", touch);
      window.removeEventListener("wheel", touch);
      window.removeEventListener("touchstart", touch);
      window.removeEventListener("scroll", touch);
      window.removeEventListener("pagehide", onPageHide);
      document.removeEventListener("visibilitychange", onVisibility);
      flush(true);
    };
  }, [enabled, flush]);
}
