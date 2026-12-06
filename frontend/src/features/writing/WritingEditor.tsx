import { useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/page";
import { OutputTargets, useOutputTargets } from "@/features/output/OutputTargets";
import { api } from "@/lib/api";
import { WritingChart } from "./WritingChart";
import { WritingFeedback } from "./WritingFeedback";
import { useWritingTimer } from "./useWritingTimer";
import type { Task, WritingEntry } from "./types";
import { draftKey, KIND_LABEL, MINUTES, promptKey, readWritingValue, wordCount, writeWritingValue } from "./utils";

interface Submission {
  readonly requestId: string;
  readonly taskId: string;
  readonly kind: Task["kind"];
  readonly prompt: string;
  readonly essay: string;
  readonly seconds: number | null;
  readonly targetWords: readonly string[];
}

function newRequestId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), value => value.toString(16).padStart(2, "0")).join("");
}

export const HISTORY_CHANGE = "echoloop:writing-history-change";

export function WritingEditor({ task, minWords, hasApi, targets, onBack }: {
  task: Task;
  minWords: number;
  hasApi: boolean;
  targets: ReturnType<typeof useOutputTargets>;
  onBack: () => void;
}) {
  const essayKey = draftKey(task.id, task.kind);
  const [essay, setEssay] = useState(() => readWritingValue(essayKey));
  const [prompt, setPrompt] = useState(() => task.prompt || readWritingValue(promptKey(task.kind)));
  const [draftNote, setDraftNote] = useState(() => essay ? "已恢复上次的草稿" : "");
  const [entry, setEntry] = useState<WritingEntry | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const mounted = useRef(false);
  const revision = useRef(0);
  const inFlight = useRef<Submission | null>(null);
  const retry = useRef<Submission | null>(null);
  const composing = useRef(false);
  const focus = useRef<HTMLTextAreaElement>(null);
  const result = useRef<HTMLDivElement>(null);
  const scrollToResult = useRef(false);
  const timer = useWritingTimer(MINUTES[task.kind]);
  const translation = task.kind === "cet6_trans";
  const minSubmit = translation ? 25 : 40;
  const count = wordCount(essay);

  useLayoutEffect(() => {
    mounted.current = true;
    window.scrollTo({ top: 0 });
    focus.current?.focus({ preventScroll: true });
    return () => { mounted.current = false; };
  }, []);

  useLayoutEffect(() => {
    if (entry && scrollToResult.current) {
      scrollToResult.current = false;
      result.current?.scrollIntoView({ block: "start" });
    }
  }, [entry]);

  function saveEssay(value: string) {
    if (value !== essay) {
      revision.current++;
      timer.start();
      setEssay(value);
    }
    setDraftNote(writeWritingValue(essayKey, value) ? "草稿已保存在此浏览器" : "浏览器存储不可用，草稿仅保留在当前编辑器。");
  }

  function savePrompt(value: string) {
    if (value !== prompt) revision.current++;
    setPrompt(value);
    if (!writeWritingValue(promptKey(task.kind), value)) setDraftNote("浏览器存储不可用，自选题仅保留在当前编辑器。");
  }

  async function submit() {
    if (inFlight.current || !hasApi || composing.current) return;
    const promptText = prompt.trim(), essayText = essay.trim();
    setNote("");
    if (!promptText) { setError("请先粘贴题目。"); focus.current?.focus(); return; }
    if (count < minSubmit) { setError(`至少写 ${minSubmit} 个词再批改。`); return; }
    const targetWords = [...targets.selected];
    const previous = retry.current;
    const snapshot: Submission = previous?.taskId === task.id && previous.kind === task.kind &&
        previous.prompt === promptText && previous.essay === essayText &&
        previous.targetWords.join("\n") === targetWords.join("\n")
      ? previous
      : { requestId: newRequestId(), taskId: task.id, kind: task.kind, prompt: promptText,
          essay: essayText, seconds: timer.seconds(), targetWords };
    const submittedRevision = revision.current;
    inFlight.current = snapshot;
    retry.current = snapshot;
    setBusy(true);
    setError("");
    const { requestId, ...body } = snapshot;
    try {
      const saved = await api<WritingEntry>("/api/writing/mark", {
        method: "POST",
        headers: { "X-EchoLoop-Writing-Request": requestId },
        body: JSON.stringify(body),
      });
      if (!mounted.current) return;
      retry.current = null;
      const unchanged = revision.current === submittedRevision;
      if (unchanged) timer.stop();
      scrollToResult.current = unchanged;
      setEntry(saved);
      setNote(unchanged ? "已批改，结果已保存到「我的练习」。" : "提交版本已批改，当前草稿已保留。");
    } catch (reason) {
      if (mounted.current) setError(`${(reason as Error).message}。可重试，或到「我的练习」查看已保存的结果。`);
    } finally {
      inFlight.current = null;
      if (mounted.current) setBusy(false);
      window.dispatchEvent(new Event(HISTORY_CHANGE));
    }
  }

  return <section className="writing-editor" aria-label="写作练习">
    <div className="writing-actions"><Button variant="outline" size="sm" onClick={onBack}>← 换一道题</Button>
      <p className="writing-meta">{KIND_LABEL[task.kind]} · 建议 {MINUTES[task.kind]} 分钟
        {translation ? " · 段落汉译英" : ` · 至少 ${minWords} 词`}</p>
    </div>
    {task.id ? <p className="writing-prompt writing-text" lang={translation ? "zh-CN" : "en"}>{task.prompt}</p>
      : <Field label={translation ? "翻译原文" : "自选题目"}>
        <textarea ref={focus} rows={3} value={prompt} onChange={event => savePrompt(event.currentTarget.value)}
          onCompositionEnd={event => savePrompt(event.currentTarget.value)}
          placeholder={translation ? "把要翻译的中文段落粘贴在这里" : "把题目粘贴在这里（英文）"} />
      </Field>}
    {task.chart && <WritingChart chart={task.chart} />}
    <OutputTargets targets={targets} locked={false} />
    <div className="writing-actions writing-meta">
      <span id="writing-word-count"><strong>{count}</strong> 词{translation ?
        ` · 批改至少 ${minSubmit} 词${count < minSubmit ? `（还差 ${minSubmit - count} 词）` : ""}`
        : <> / {minWords} 词{count < minWords ? ` · 还差 ${minWords - count} 词` : " · 字数够了"}</>}</span>
      <span role="timer" aria-label="写作计时" className={timer.overtime ? "writing-error writing-timer" : "writing-timer"}>{timer.text}</span>
      <span className="sr-only" role="status">{timer.overtime ? "已超时，可以继续作答。" : ""}</span>
      {draftNote && <span>{draftNote}</span>}
    </div>
    <Field label={translation ? "你的英文译文" : "你的作文"}>
      <textarea ref={task.id ? focus : undefined} className="writing-essay" lang="en" spellCheck={false}
        aria-describedby="writing-word-count" placeholder="计时从你开始打字算起。" value={essay}
        onChange={event => saveEssay(event.currentTarget.value)}
        onCompositionStart={() => { composing.current = true; }}
        onCompositionEnd={event => { composing.current = false; saveEssay(event.currentTarget.value); }} />
    </Field>
    <div className="writing-actions">
      <Button disabled={busy || !hasApi} onClick={() => void submit()}>{busy ? "正在批改…" : "提交批改"}</Button>
      {busy && <span role="status">可以继续写作，评分对应提交时的版本。</span>}
      {note && <span role="status">{note}</span>}
      {error && <span className="writing-error" role="alert">{error}</span>}
    </div>
    {entry && <div ref={result} className="writing-result-anchor">
      {(entry.essay !== essay.trim() || entry.prompt !== prompt.trim()) && <p className="writing-meta">下方是提交版本的反馈。</p>}
      <WritingFeedback entry={entry} />
    </div>}
  </section>;
}
