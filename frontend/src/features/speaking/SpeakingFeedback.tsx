import { Button } from "@/components/ui/button";
import { TargetOutcome } from "@/features/output/TargetOutcome";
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

export function SpeakingFeedback({ entry, onSample }: { entry: TestEntry; onSample: (text: string) => void }) {
  const result = entry.result;
  if (!result) return null;
  const rewardKey = `speakingReward:${entry.id || entry.rec || `${entry.at}:${entry.part}:${entry.question}`}`;
  const scale = result.scale ?? (entry.mode === "cet6" ? "cet15" : "ielts9");
  return <section className="speaking-result" aria-label="AI 评分与反馈">
    <TargetOutcome result={result} rewardKey={rewardKey} />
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
