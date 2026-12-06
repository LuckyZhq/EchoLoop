import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Notice, PageHeader } from "@/components/ui/page";
import { useOutputTargets } from "@/features/output/OutputTargets";
import { api, legacyUrl } from "@/lib/api";
import { HISTORY_CHANGE, WritingEditor } from "./WritingEditor";
import { WritingHistory } from "./WritingHistory";
import type { Kind, Task, WritingInfo, WritingTab } from "./types";
import { draftKey, KIND_LABEL, MINUTES, promptKey, readWritingValue, taskType, writeWritingValue } from "./utils";
import "./writing.css";

const tabs = [...Object.keys(KIND_LABEL) as Kind[], "mine"] as const;

export function WritingPage() {
  const [info, setInfo] = useState<WritingInfo | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<WritingTab | undefined>(() => {
    const saved = readWritingValue("writingTab");
    return tabs.find(id => id === saved);
  });
  const [task, setTask] = useState<Task | null>(null);
  const request = useRef<AbortController | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const returnTo = useRef<string | null>(null);
  const targets = useOutputTargets();
  const activeTab = tab ?? "cet6_essay";

  const refresh = useCallback(() => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const { signal } = controller;
    setError("");
    void api<WritingInfo>("/api/writing", { signal, cache: "no-store" }).then(value => {
      if (signal.aborted) return;
      setTab(current => current ?? (value.track === "ielts" ? "task2" : "cet6_essay"));
      setInfo(value);
    }).catch(reason => { if (!signal.aborted) setError(reason.message); });
  }, []);

  useEffect(() => {
    refresh();
    window.addEventListener(HISTORY_CHANGE, refresh);
    window.addEventListener("focus", refresh);
    return () => {
      request.current?.abort();
      window.removeEventListener(HISTORY_CHANGE, refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [refresh]);

  useEffect(() => { if (tab) writeWritingValue("writingTab", tab); }, [tab]);

  useLayoutEffect(() => {
    if (!task && returnTo.current !== null && list.current) {
      list.current.querySelector<HTMLElement>(`[data-writing-task="${CSS.escape(returnTo.current)}"]`)?.focus();
      returnTo.current = null;
    }
  }, [task]);

  function select(next: WritingTab) {
    returnTo.current = null;
    writeWritingValue("writingTab", next);
    setTab(next);
    setTask(null);
    if (next === "mine") refresh();
  }

  function deleted(id: string) {
    setInfo(value => value && ({ ...value, history: value.history.filter(item => item.id !== id) }));
    window.dispatchEvent(new Event(HISTORY_CHANGE));
  }

  const items = activeTab === "mine" ? [] : info?.tasks[activeTab === "letter" ? "letters" : activeTab] ?? [];
  return <section data-testid="modern-writing" className="writing-page">
    <PageHeader title="写作与翻译" actions={<Button asChild size="sm" variant="outline">
      <a href={legacyUrl("/writing")}>使用旧版写作与翻译</a>
    </Button>} />
    {error && <Notice kind="error" retry={refresh}>{error}</Notice>}
    {!info ? (!error && <p role="status">正在加载题库…</p>) : <>
      <nav className="writing-actions writing-tabs" aria-label="练习题型">
        {tabs.map(id => <Button key={id} size="sm" variant="outline" aria-pressed={activeTab === id} onClick={() => select(id)}>
          {id === "mine" ? "我的练习" : KIND_LABEL[id]}
        </Button>)}
      </nav>
      {!info.hasApi && <Notice>可以先限时练习并保存草稿。AI 批改需要先<a className="underline" href="#/settings/services">配置 API</a>。</Notice>}
      {activeTab === "mine" ? <WritingHistory items={info.history} onDeleted={deleted} />
        : task ? <WritingEditor key={task.id || task.kind} task={task} minWords={info.minWords[task.kind]} hasApi={info.hasApi}
          targets={targets} onBack={() => { returnTo.current = task.id; setTask(null); }} />
        : <div ref={list} className="writing-task-list" aria-label={KIND_LABEL[activeTab]}>
          {!items.length && <EmptyState title="这个题型暂无题目" detail="可以粘贴自选题目继续练习。" />}
          {items.map(item => <button type="button" className="writing-task" key={item.id} data-writing-task={item.id}
            onClick={() => setTask({ ...item, kind: activeTab })}>
            <Badge>{taskType(item)}</Badge>
            <span className="writing-text" lang={activeTab === "cet6_trans" ? "zh-CN" : "en"}>{item.prompt}</span>
            <small className="writing-meta">{MINUTES[activeTab]} 分钟 · {activeTab === "cet6_trans" ? "段落汉译英" : `至少 ${info.minWords[activeTab]} 词`}
              {readWritingValue(draftKey(item.id, activeTab)) && " · 有草稿"}</small>
          </button>)}
          <button type="button" className="writing-task" data-writing-task="" onClick={() => setTask({ id: "", kind: activeTab, prompt: "" })}>
            <Badge tone="info">自己出题</Badge>
            <span>{activeTab === "cet6_trans" ? "粘贴一段中文来翻译" : "粘贴一道题目来写"}</span>
            <small className="writing-meta">{readWritingValue(draftKey("", activeTab)) || readWritingValue(promptKey(activeTab)) ? "有草稿" : `建议 ${MINUTES[activeTab]} 分钟`}</small>
          </button>
        </div>}
    </>}
  </section>;
}
