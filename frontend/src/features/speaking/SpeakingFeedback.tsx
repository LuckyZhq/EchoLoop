import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { post } from "@/lib/api";
import { fmtTime } from "@/lib/legacy";
import type { Delivery, Feedback, TestEntry } from "./types";

export function band(score?: number | null, scale?: Feedback["scale"], grade?: string | null) {
  if (score == null || !Number.isFinite(score)) return "–";
  const value = score.toFixed(1);
  return scale === "cet15" ? grade ? `${grade} (${value})` : `${value}/15` : value;
}
export function DeliveryStats({ data }: { data: Delivery }) {
  const pace = data.wpm < 90 ? "偏慢" : data.wpm > 190 ? "偏快" : "自然";
  const items = [
    [fmtTime(data.seconds), "说话时长"],
    [data.wpm, `每分钟词数 · ${pace}`],
    [data.pauses, "1 秒以上停顿"],
    [data.fillers, "um / uh 等填充词"],
    [data.distinct, "不同单词"],
  ];
  return <>
    <dl className="speaking-stats">{items.map(([value, title]) => <div key={title}><dt>{title}</dt><dd>{value}</dd></div>)}</dl>
    {!!data.unclear?.length && <p className="speaking-meta">识别不太确定的词：{data.unclear.join("、")}</p>}
  </>;
}

const rewarded = new Set<string>();
const pending = new Map<string, Promise<number>>();
const prefix = "speakingReward:";
function hasReward(key: string) {
  if (rewarded.has(key)) return true;
  try { return localStorage.getItem(key) === "1"; } catch { return false; }
}
function requestReward(key: string, words: string[]) {
  const running = pending.get(key);
  if (running) return running;
  const send = async () => {
    if (hasReward(key)) return 0;
    const result = await post<{ rewarded?: string[] }>("/api/output/reward", { words });
    rewarded.add(key);
    try { localStorage.setItem(key, "1"); } catch { /* keep this session's completion */ }
    return result.rewarded?.length ?? 0;
  };
  const operation = (navigator.locks ? navigator.locks.request(key, send) : send()).finally(() => pending.delete(key));
  pending.set(key, operation);
  return operation;
}

function Reward({ entry, words }: { entry: TestEntry; words: string[] }) {
  const key = prefix + (entry.id || entry.rec || `${entry.at}:${entry.part}:${entry.question}`);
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
      setStatus(`已为 ${count} 个词记入复习。`);
    } catch (reason) { setStatus((reason as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="speaking-actions">
    <Button variant="outline" size="sm" disabled={done || busy} onClick={() => void reward()}>
      {done ? "已记入复习" : busy ? "正在记录…" : "为已用出的词记一次复习"}
    </Button>
    {status && <span role="status">{status}</span>}
  </div>;
}

export function SpeakingFeedback({ entry, onSample }: { entry: TestEntry; onSample: (text: string) => void }) {
  const result = entry.result;
  if (!result) return null;
  const used = result.usedTargetWords || [];
  const missed = result.missedTargetWords || [];
  const scale = result.scale ?? (entry.mode === "cet6" ? "cet15" : "ielts9");
  return <section className="speaking-result" aria-label="AI 评分与反馈">
    {(used.length > 0 || missed.length > 0) && <section className="speaking-target-outcome">
      <h3>目标词产出 · 命中 {used.length} / {used.length + missed.length}</h3>
      <ul>{used.map(item => <li key={item.word}>已使用 <b>{item.word}</b>（{item.matched}）</li>)}
        {missed.map(word => <li key={word}>未使用 <b>{word}</b></li>)}</ul>
      {used.length > 0 && <Reward entry={entry} words={used.map(item => item.word)} />}
    </section>}
    <h3>估计总评 <strong>{band(result.overall, scale, result.grade)}</strong></h3>
    <dl className="speaking-criteria">{result.criteria?.map((item, index) => <div key={index}>
      <dt>{item.name} <strong>{band(item.band, scale)}</strong></dt><dd>{item.comment}</dd>
    </div>)}</dl>
    <p className="speaking-meta">AI 按{scale === "cet15" ? "六级口语 15 分制" : "雅思口语 9 分制"}估分。发音分根据识别结果和语速粗略估计。</p>
    {[[ "做得好的地方", result.strengths ], [ "下一步重点", result.improve ]].map(([title, items]) =>
      Array.isArray(items) && items.length > 0 && <section key={String(title)}><h4>{title}</h4>
        <ul>{items.map((text, i) => <li key={i}>{text}</li>)}</ul>
      </section>)}
    {!!result.corrections?.length && <section><h4>改错</h4><ul>
      {result.corrections.map((item, i) => <li key={i}><s>{item.original}</s> → <b>{item.better}</b><p>{item.why}</p></li>)}
    </ul></section>}
    {!!result.vocabulary?.length && <section><h4>换个更好的说法</h4><ul>
      {result.vocabulary.map((item, i) => <li key={i}><s>{item.instead}</s> → <b>{item.try}</b><p>{item.why}</p></li>)}
    </ul></section>}
    {result.sample && <section><div className="speaking-actions"><h4>参考回答</h4>
      <Button size="xs" variant="outline" onClick={() => onSample(result.sample!)}>朗读参考回答</Button>
    </div><p className="speaking-sample" lang="en">{result.sample}</p></section>}
  </section>;
}
