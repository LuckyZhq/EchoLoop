import { useEffect, useRef, useState } from "react";
import { fmtTime } from "@/lib/legacy";

export function useWritingTimer(minutes: number) {
  const startedAt = useRef<number | null>(null);
  const accumulated = useRef(0);
  const hasStarted = useRef(false);
  const [running, setRunning] = useState(false);
  const [elapsed, setElapsed] = useState<number | null>(null);
  const seconds = () => hasStarted.current
    ? accumulated.current + (startedAt.current === null ? 0 : (performance.now() - startedAt.current) / 1000)
    : null;

  useEffect(() => {
    if (!running) return;
    const tick = () => setElapsed(Math.floor(seconds() ?? 0));
    tick();
    const timer = window.setInterval(tick, 250);
    return () => window.clearInterval(timer);
  }, [running]);

  const left = minutes * 60 - (elapsed ?? 0);
  return {
    start: () => {
      if (startedAt.current !== null) return;
      if (!hasStarted.current) {
        hasStarted.current = true;
        accumulated.current = 0;
      }
      startedAt.current = performance.now();
      setRunning(true);
    },
    stop: () => {
      if (startedAt.current !== null) {
        accumulated.current += (performance.now() - startedAt.current) / 1000;
        startedAt.current = null;
      }
      setRunning(false);
      setElapsed(hasStarted.current ? Math.floor(accumulated.current) : null);
    },
    seconds: () => { const value = seconds(); return value === null ? null : Math.round(value); },
    text: `${elapsed === null ? "限时" : left >= 0 ? "剩余" : "超时"} ${fmtTime(Math.abs(left))}`,
    overtime: left < 0,
  };
}
