import { useEffect, useRef, useState } from "react";
import { fmtTime } from "@/lib/legacy";

export function useWritingTimer(minutes: number) {
  const startedAt = useRef<number | null>(null);
  const [running, setRunning] = useState(false);
  const [elapsed, setElapsed] = useState<number | null>(null);
  const seconds = () => startedAt.current === null ? null : (performance.now() - startedAt.current) / 1000;

  useEffect(() => {
    if (!running) return;
    const tick = () => setElapsed(Math.floor((performance.now() - startedAt.current!) / 1000));
    tick();
    const timer = window.setInterval(tick, 250);
    return () => window.clearInterval(timer);
  }, [running]);

  const left = minutes * 60 - (elapsed ?? 0);
  return {
    start: () => {
      startedAt.current ??= performance.now();
      setRunning(true);
    },
    stop: () => {
      const value = seconds();
      if (value !== null) setElapsed(Math.floor(value));
      setRunning(false);
    },
    seconds: () => { const value = seconds(); return value === null ? null : Math.round(value); },
    text: `${elapsed === null ? "限时" : left >= 0 ? "剩余" : "超时"} ${fmtTime(Math.abs(left))}`,
    overtime: left < 0,
  };
}
