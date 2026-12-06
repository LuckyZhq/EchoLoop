import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { post } from "@/lib/api";
import "./output.css";

const rewarded = new Set<string>();
const pending = new Map<string, Promise<number>>();
function hasReward(key: string) {
  if (rewarded.has(key)) return true;
  try { return localStorage.getItem(key) === "1"; } catch { return false; }
}
function requestReward(key: string, words: string[]) {
  const running = pending.get(key);
  if (running) return running;
  const send = async () => {
    if (hasReward(key)) return 0;
    const result = await post<{ rewarded?: string[] }>("/api/output/reward", { words, key });
    rewarded.add(key);
    try { localStorage.setItem(key, "1"); } catch { /* keep this session's completion */ }
    return result.rewarded?.length ?? 0;
  };
  const operation = (navigator.locks ? navigator.locks.request(key, send) : send()).finally(() => pending.delete(key));
  pending.set(key, operation);
  return operation;
}

export function OutputReward({ rewardKey: key, words }: { rewardKey: string; words: string[] }) {
  const [done, setDone] = useState(() => hasReward(key));
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  useEffect(() => {
    const sync = () => setDone(hasReward(key));
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [key]);
  async function reward() {
    if (busy || hasReward(key)) { setDone(hasReward(key)); return; }
    setBusy(true);
    setStatus("");
    try {
      const count = await requestReward(key, words);
      setDone(true);
      setStatus(count ? `已为 ${count} 个词记入复习。` : "没有新的词需要记入复习。");
    } catch (reason) { setStatus((reason as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="output-actions">
    <Button variant="outline" size="sm" disabled={done || busy} onClick={() => void reward()}>
      {done ? "已记入复习" : busy ? "正在记录…" : "为已用出的词记一次复习"}
    </Button>
    {status && <span role="status">{status}</span>}
  </div>;
}
