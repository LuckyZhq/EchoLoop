import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { SettingsSection } from "./Preferences";

interface Row {
  requests: number;
  input: number;
  output: number;
  reasoning: number;
  timeouts: number;
  cost: number;
}
interface Usage {
  today: Row;
  month: Row;
  all: Row;
  byPurpose: Record<string, Row>;
}

const PURPOSES: Record<string, string> = {
  subtitles: "字幕翻译", meanings: "单词释义", examples: "单词本例句", article: "分级文章",
  writing: "作文批改", speaking: "口语评分", interface: "界面翻译", other: "其他",
};
const tokens = (n: number) => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : String(n);
const cost = (row: Row) => row.cost >= 0.01 ? `约 ¥${row.cost.toFixed(2)}` : row.cost > 0 ? "不到 ¥0.01" : row.requests ? "只统计 token" : "¥0.00";

function Cell({ label, row }: { label: string; row: Row }) {
  return <div className="usage-cell">
    <span>{label}</span><b>{cost(row)}</b>
    <small>{row.requests} 次请求 · 输入 {tokens(row.input)} · 输出 {tokens(row.output)} token{row.timeouts ? ` · ${row.timeouts} 次超时` : ""}</small>
  </div>;
}

export function UsageSettings() {
  const [usage, setUsage] = useState<Usage>();
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<Usage>("/api/usage", { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setUsage(value); })
      .catch(reason => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : String(reason));
      });
    return () => controller.abort();
  }, []);

  const rows = usage ? Object.entries(usage.byPurpose).sort((a, b) => b[1].cost - a[1].cost || b[1].output - a[1].output) : [];
  return <SettingsSection
    title="API 用量"
    description="每次调用 API 都记在这台电脑上。DeepSeek 按官方价格估算费用（工作日白天的高峰时段全价，其余时段半价），其他服务商只统计 token。实际扣费以服务商账单为准。">
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p>
      : !usage ? <p role="status" className="text-sm text-muted-foreground">正在统计…</p>
      : <>
        <div className="usage-grid"><Cell label="今天" row={usage.today} /><Cell label="本月" row={usage.month} /><Cell label="全部" row={usage.all} /></div>
        {rows.length > 0 && <>
          <h3 className="usage-head">本月按用途</h3>
          <div className="storage-list">{rows.map(([key, row]) => <div className="usage-row" key={key}>
            <span>{PURPOSES[key] || PURPOSES.other}</span>
            <span className="storage-meta">{row.requests} 次请求 · 输出 {tokens(row.output)} token{row.reasoning ? ` · 其中思考 ${tokens(row.reasoning)}` : ""}</span>
            <b>{cost(row)}</b>
          </div>)}</div>
        </>}
      </>}
  </SettingsSection>;
}
