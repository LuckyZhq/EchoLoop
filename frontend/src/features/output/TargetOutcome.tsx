import { OutputReward } from "./OutputReward";
import type { TargetOutcomeData } from "./types";

export function TargetOutcome({ result, rewardKey }: { result: TargetOutcomeData; rewardKey: string }) {
  const used = result.usedTargetWords ?? [];
  const missed = result.missedTargetWords ?? [];
  if (!used.length && !missed.length) return null;
  return <section className="output-outcome">
    <h3>目标词产出 · 命中 {used.length} / {used.length + missed.length}</h3>
    <ul>
      {used.map(item => <li key={item.word}>已使用 <b>{item.word}</b>（{item.matched}）</li>)}
      {missed.map(word => <li key={word}>未使用 <b>{word}</b></li>)}
    </ul>
    {!!used.length && <OutputReward key={rewardKey} rewardKey={rewardKey} words={used.map(item => item.word)} />}
  </section>;
}
