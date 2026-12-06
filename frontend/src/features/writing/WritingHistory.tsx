import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { EmptyState, Notice } from "@/components/ui/page";
import { api } from "@/lib/api";
import { WritingChart } from "./WritingChart";
import { WritingFeedback } from "./WritingFeedback";
import type { WritingEntry, WritingHistoryItem } from "./types";
import { KIND_LABEL, score, scoreScale } from "./utils";

export function WritingHistory({ items, onDeleted }: {
  items: WritingHistoryItem[];
  onDeleted: (id: string) => void;
}) {
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<WritingEntry | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState<WritingHistoryItem | null>(null);
  const [deleteError, setDeleteError] = useState("");
  const [busy, setBusy] = useState(false);
  const pendingDelete = useRef(false);
  const result = useRef<HTMLElement>(null);
  const selectedId = items.some(item => item.id === selected) ? selected : "";

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    const { signal } = controller;
    void api<WritingEntry>(`/api/writing/${encodeURIComponent(selectedId)}`, { signal }).then(value => {
      if (!signal.aborted) setDetail(value);
    }).catch(reason => { if (!signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [selectedId, attempt]);

  useLayoutEffect(() => { result.current?.scrollIntoView({ block: "start" }); }, [detail]);

  async function remove() {
    if (!confirm || pendingDelete.current) return;
    const { id } = confirm;
    pendingDelete.current = true;
    setBusy(true);
    setDeleteError("");
    try {
      await api(`/api/writing/${encodeURIComponent(id)}`, { method: "DELETE" });
      onDeleted(id);
      setSelected(value => value === id ? "" : value);
      setDetail(value => value?.id === id ? null : value);
      setError("");
    } catch (reason) {
      setDeleteError((reason as Error).message);
    } finally {
      setConfirm(null);
      setBusy(false);
      pendingDelete.current = false;
    }
  }

  return <section className="writing-history" aria-label="我的练习">
    {deleteError && <Notice kind="error">{deleteError}</Notice>}
    {items.length ? <ul className="writing-history-list">
      {items.map(item => {
        const scale = scoreScale(item.kind, item.scale);
        return <li key={item.id}>
          <button type="button" className="writing-history-item" aria-pressed={selectedId === item.id} onClick={() => {
            setSelected(item.id);
            setDetail(null);
            setError("");
            setAttempt(value => value + 1);
          }}>
            <b>{score(item.overall, scale)}</b>
            <span className="writing-history-copy"><small className="writing-meta">
              {KIND_LABEL[item.kind]} · {new Date(item.at * 1000).toLocaleDateString()} · {item.words} 词
              {scale === "cet15" && item.scaled != null && ` · 折合 ${item.scaled} / 106.5`}
            </small><span>{item.prompt}</span></span>
          </button>
          <Button size="xs" variant="outline" aria-label="删除这篇练习" onClick={() => setConfirm(item)}>删除</Button>
        </li>;
      })}
    </ul> : <EmptyState title="还没有批改过的作文或翻译。" />}
    {selectedId && (error ? <Notice kind="error" retry={() => {
      setError("");
      setAttempt(value => value + 1);
    }}>{error}</Notice> : detail?.id === selectedId ? <article className="writing-history-detail" ref={result}>
      <header><h2>练习详情</h2><p className="writing-prompt writing-text" lang={detail.kind === "cet6_trans" ? "zh-CN" : "en"}>{detail.prompt}</p></header>
      {detail.chart && <WritingChart chart={detail.chart} />}
      <WritingFeedback entry={detail} />
    </article> : <p role="status">正在加载练习…</p>)}
    <ConfirmDialog open={confirm !== null} title="删除这篇练习和批改结果吗？" description={confirm?.prompt}
      confirmLabel="删除" danger busy={busy} onConfirm={() => void remove()}
      onOpenChange={open => { if (!open && !pendingDelete.current) setConfirm(null); }} />
  </section>;
}
