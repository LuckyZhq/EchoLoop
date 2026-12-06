import { TargetOutcome } from "@/features/output/TargetOutcome";
import { fmtTime } from "@/lib/legacy";
import { MarkedEssay } from "./MarkedEssay";
import type { WritingEntry } from "./types";
import { score, scoreScale } from "./utils";

function FeedbackList({ title, items }: { title: string; items?: string[] }) {
  return items?.length ? <section><h3>{title}</h3><ul>{items.map((item, i) => <li key={i}>{item}</li>)}</ul></section> : null;
}

export function WritingFeedback({ entry }: { entry: WritingEntry }) {
  const { kind, essay, result, words, seconds } = entry;
  const scale = scoreScale(kind, result.scale);
  const translation = kind === "cet6_trans";
  const corrections = result.corrections ?? [];
  return <section className="writing-feedback" aria-label="AI 批改结果">
    <header>
      <h2>AI 估计得分 <strong>{score(result.overall, scale)}</strong></h2>
      <p className="writing-meta">
        {scale === "cet15" && result.scaled != null && <>折合 {result.scaled} / 106.5 · </>}
        {words} 词{seconds != null && ` · 用时 ${fmtTime(seconds)}`}
      </p>
    </header>
    {result.summary && <p className="writing-text">{result.summary}</p>}
    {!!result.criteria?.length && <dl className="writing-criteria">{result.criteria.map((item, i) => <div key={i}>
      <dt><b>{score(item.band, scale)}</b> {item.name}</dt><dd className="writing-text">{item.comment}</dd>
    </div>)}</dl>}
    <p className="writing-meta">AI 按{scale === "cet15" ? "大学英语六级 15 分制" : "雅思写作 9 分制"}估分，仅供参考。
      {scale === "ielts9" && "同一篇作文多次批改可能相差半分。"}</p>
    <TargetOutcome result={result} rewardKey={`writingReward:${entry.id}`} />
    <FeedbackList title="做得好的地方" items={result.strengths} />
    <FeedbackList title="下一步重点" items={result.improve} />
    <section><h3>{corrections.length ? "逐句改错" : translation ? "你的译文" : "你的作文"}</h3>
      <MarkedEssay essay={essay} corrections={corrections} />
      {!!corrections.length && <ol className="writing-corrections">{corrections.map((item, i) => <li key={i}>
        <s lang="en">{item.original}</s><b lang="en">{item.better}</b><p>{item.why}</p>
      </li>)}</ol>}
    </section>
    {!!result.vocabulary?.length && <section><h3>{translation ? "地道表达与词组" : "更好的用词"}</h3>
      <ul className="writing-corrections">{result.vocabulary.map((item, i) => <li key={i}>
        <s lang="en">{item.instead}</s><b lang="en">{item.try}</b><p>{item.why}</p>
      </li>)}</ul>
    </section>}
    {result.structure && <section><h3>{translation ? "句法与翻译建议" : "结构建议"}</h3><p className="writing-text">{result.structure}</p></section>}
    {result.rewrite && <details className="writing-rewrite">
      <summary>{translation ? "14 分高分参考译文" : scale === "cet15" ? "14 分参考作文" : "8 分参考作文"}</summary>
      <p className="writing-text" lang="en">{result.rewrite}</p>
    </details>}
  </section>;
}
