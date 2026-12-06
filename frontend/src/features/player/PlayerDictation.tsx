import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { DICT_PASS, dictationVerdict, dictTokens, gradeDictation, type DictationResult } from "@/lib/legacy";
import type { DictationRecord, PlayerCue } from "./types";

export function PlayerDictation({
  cue, record, summary, wrongOnly, whisper, onWrongOnly, onReplay, onStep, onClose, onReveal, onGrade,
}: {
  cue: PlayerCue;
  record?: DictationRecord;
  summary: string;
  wrongOnly: boolean;
  whisper: boolean;
  onWrongOnly: (checked: boolean) => void;
  onReplay: (rate?: number) => void;
  onStep: (direction: number) => void;
  onClose: () => void;
  onReveal: () => void;
  onGrade: (typed: string, grade: DictationResult) => Promise<void>;
}) {
  const [input, setInput] = useState("");
  const [result, setResult] = useState<DictationResult | null>(null);
  const [hint, setHint] = useState(false);
  const [shown, setShown] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const composing = useRef(false);
  const submitting = useRef(false);
  const focus = () => field.current?.focus({ preventScroll: true });
  useEffect(focus, []);
  const replay = (rate?: number) => { onReplay(rate); focus(); };
  const submit = async () => {
    if (composing.current || submitting.current) return;
    if (shown) { onStep(1); return; }
    const typed = input.trim();
    if (!typed) { setMessage("先写下听到的内容，按 ↑ 可以重听"); return; }
    const grade = gradeDictation(cue.text, typed);
    setResult(grade);
    onReveal();
    submitting.current = true;
    setBusy(true);
    setMessage("");
    try {
      await onGrade(typed, grade);
      setShown(true);
    } catch {
      setMessage("成绩没有保存成功，可以再次检查。");
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  };

  return <section className="player-dictation" aria-label="听写">
    <div className="player-dict-head"><strong>听写</strong><span>{summary}</span>
      <label><input type="checkbox" checked={wrongOnly} onChange={event => onWrongOnly(event.target.checked)} /> 只练错句</label>
    </div>
    <form onSubmit={event => { event.preventDefault(); void submit(); }}>
      <input ref={field} aria-label="写下听到的句子" placeholder="听完写下这句，按 Enter 检查"
        autoComplete="off" autoCapitalize="off" spellCheck={false} value={input} maxLength={1000}
        onChange={event => setInput(event.target.value)} onCompositionStart={() => { composing.current = true; }}
        onCompositionEnd={() => { composing.current = false; }}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing || event.keyCode === 229) return;
          if (event.key === "ArrowUp") { event.preventDefault(); replay(); }
          if (event.key === "Escape") { event.preventDefault(); onClose(); }
          if (event.altKey && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
            event.preventDefault();
            onStep(event.key === "ArrowLeft" ? -1 : 1);
          }
        }} />
      <Button type="submit" size="sm" disabled={busy}>{busy ? "保存中…" : shown ? "下一句" : "检查"}</Button>
    </form>
    <div className="player-tools">
      <Button size="xs" variant="outline" onClick={() => replay()}>重听</Button>
      <Button size="xs" variant="outline" onClick={() => replay(0.75)}>0.75× 慢速</Button>
      <Button size="xs" variant="ghost" disabled={shown || busy} onClick={() => { setHint(true); focus(); }}>提示首字母</Button>
      <Button size="xs" variant="ghost" disabled={shown || busy} onClick={() => {
        setShown(true); setResult(null); setMessage(""); onReveal(); focus();
      }}>看答案</Button>
    </div>
    <div aria-live="polite">
      {message && <p role="status">{message}</p>}
      {result ? <div className="dictation-result">
        <div className={`dictation-score ${result.score >= DICT_PASS ? "good" : "bad"}`}>
          得分 {Math.round(result.score * 100)}% <span>{dictationVerdict(result.score)}</span>
        </div>
        <p className="dictation-words" lang="en">{result.words.map((word, index) => <span key={index} className={`dw ${word.s}`}>
          {word.s !== "ok" && word.typed && <s>{word.typed}</s>}{word.text} </span>)}</p>
        {!!result.extras.length && <p>多写了：{result.extras.join("、")}</p>}
        <div className="dictation-legend"><span className="dw spell">拼写</span><span className="dw wrong">听错</span><span className="dw miss">漏听</span></div>
      </div> : shown ? <p>{cue.text} <small>这次查看未记成绩。</small></p>
        : hint ? <p className="player-hint">{dictTokens(cue.text).map(word => word[0] + "_".repeat(word.length - 1)).join(" ")}</p> : null}
      {record && <p className="player-meta">上次 {Math.round(record.score * 100)}% · 最好 {Math.round((record.best ?? record.score) * 100)}% · 已练 {record.tries} 次</p>}
    </div>
    <p className="player-meta">Enter 检查 / 下一句 · ↑ 重听 · Alt + ←/→ 切句 · Esc 退出</p>
    {whisper && <p className="player-meta">字幕来自本机语音识别，个别词可能不准。英式、美式拼写都可得分。</p>}
  </section>;
}
