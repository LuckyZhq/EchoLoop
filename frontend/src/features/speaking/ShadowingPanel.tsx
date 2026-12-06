import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice } from "@/components/ui/page";
import { api, post } from "@/lib/api";
import { gradeDictation, type DictationResult } from "@/lib/legacy";
import { RecordButton, RecordingStatus, recordingActive } from "./RecordingControls";
import { useAudioRecorder } from "./useAudioRecorder";
import { useSpeakingAudio } from "./useSpeakingAudio";
import { readSpeakingPref, recognize, writeSpeakingPref } from "./utils";
import type { Recognition, Sentence, Source } from "./types";

const LIMIT = 30;

function ShadowResult({ grade, recognized, sentence }: { grade: DictationResult; recognized: Recognition; sentence: Sentence }) {
  const score = Math.round(grade.score * 100);
  const verdict = score >= 95 ? "非常清楚" : score >= 80 ? "大部分读对了，看看标出来的词"
    : score >= 60 ? "对照红色的词，再听一遍原句" : "先放慢跟读，一次读半句";
  const stats = recognized.stats;
  const pace = stats.seconds ? stats.words / stats.seconds : 0;
  const modelPace = sentence.source === "video" && sentence.end > sentence.start
    ? sentence.text.split(/\s+/).length / (sentence.end - sentence.start) : 0;
  return <section className="speaking-result" aria-label="跟读结果">
    <h3>识别文本匹配 <strong>{score}%</strong></h3>
    <p>{verdict}</p>
    <p className="dictation-words" lang="en">{grade.words.map((word, i) => <span key={i} className={`dw ${word.s}`}>
      {word.typed && word.s !== "ok" && word.s !== "miss" && <s>{word.typed}</s>}{word.text} </span>)}</p>
    {!!grade.extras.length && <p>多读了：{grade.extras.join("、")}</p>}
    <div className="dictation-legend"><span className="dw spell">接近</span><span className="dw wrong">识别成其他词</span><span className="dw miss">未识别</span></div>
    <p>识别到：<span lang="en">{recognized.text || "（没有识别到英文）"}</span></p>
    <p className="speaking-meta">说话时长 {stats.seconds} 秒 · {stats.wpm} 词/分钟
      {pace > 0 && modelPace > 0 && ` · 你 ${pace.toFixed(1)} 词/秒 · 原句 ${modelPace.toFixed(1)} 词/秒${pace < modelPace * .75 ? "（可以再连贯一些）" : ""}`}</p>
    {!!stats.unclear?.length && <p className="speaking-meta">识别不太确定的词：{stats.unclear.join("、")}</p>}
  </section>;
}

export function ShadowingPanel({ active, hasVideo, onSaved }: { active: boolean; hasVideo: boolean; onSaved: () => void }) {
  const [source, setSource] = useState<Source>(() => hasVideo && readSpeakingPref("speakingSource", "video") !== "passage" ? "video" : "passage");
  const [hide, setHide] = useState(() => readSpeakingPref("speakingHide", "0") === "1");
  const [revealed, setRevealed] = useState(false);
  const [sentences, setSentences] = useState<Sentence[]>([]);
  const [index, setIndex] = useState(0);
  const [reload, setReload] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [blob, setBlob] = useState<Blob | null>(null);
  const [result, setResult] = useState<{ grade: DictationResult; recognized: Recognition; sentence: Sentence } | null>(null);
  const revision = useRef(0);
  const recorder = useAudioRecorder();
  const audio = useSpeakingAudio();
  const sentence = sentences[index];
  const busy = recordingActive(recorder.phase);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError("");
    void api<{ sentences: Sentence[] }>(`/api/speaking/sentences?source=${source}`, { signal }).then(out => {
      if (signal.aborted) return;
      if (!out.sentences.length && source === "video") { setSource("passage"); return; }
      setSentences(out.sentences);
      setIndex(0);
      setLoading(false);
    }).catch(reason => { if (!signal.aborted) { setError(reason.message); setLoading(false); } });
    return () => controller.abort();
  }, [source, reload]);

  const { cancel } = recorder;
  const { stop: stopAudio } = audio;
  useLayoutEffect(() => {
    if (!active) { cancel(); stopAudio(); }
  }, [active, cancel, stopAudio]);

  function reset() {
    revision.current++;
    recorder.cancel();
    audio.stop();
    setBlob(null);
    setResult(null);
    setRevealed(false);
  }
  function changeSource(next: Source) {
    if (next === source) return;
    reset();
    setSentences([]);
    setLoading(true);
    setSource(next);
    writeSpeakingPref("speakingSource", next);
  }
  function next() {
    if (!sentence || loading) return;
    reset();
    if (index + 1 < sentences.length) setIndex(index + 1);
    else { setLoading(true); setSentences([]); setReload(value => value + 1); }
  }
  function listen() {
    if (!sentence || busy) return;
    if (sentence.source === "video") audio.clip(sentence.media, sentence.start, sentence.end, sentence.text);
    else void audio.speak(sentence.text, 1);
  }
  function toggle() {
    if (recorder.phase === "recording" || recorder.phase === "requesting") { recorder.stop(); return; }
    if (!sentence || loading || busy || !recorder.supported) return;
    audio.stop();
    setBlob(null);
    setResult(null);
    const original = sentence;
    const run = revision.current;
    void recorder.start(LIMIT, async (clip, signal) => {
      setBlob(clip);
      const recognized = await recognize(clip, signal);
      if (signal.aborted || revision.current !== run) return;
      const grade = gradeDictation(original.text, recognized.text);
      setResult({ grade, recognized, sentence: original });
      await post("/api/speaking/shadow", { text: original.text, score: grade.score, source: original.source, rec: recognized.rec });
      onSaved();
    });
  }

  useEffect(() => {
    if (!active) return;
    const keyboard = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat || event.ctrlKey || event.metaKey ||
          event.altKey || window.getSelection()?.toString().trim() || document.querySelector('[role="dialog"][data-state="open"]')) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest("input, textarea, select, [contenteditable]:not([contenteditable=false]), audio, button, a, summary, [role=button]")) return;
      if (event.code === "Space" || event.key === " ") { event.preventDefault(); toggle(); }
      else if (event.key.toLowerCase() === "r") { event.preventDefault(); listen(); }
      else if (event.key === "ArrowRight") { event.preventDefault(); next(); }
    };
    document.addEventListener("keydown", keyboard);
    return () => document.removeEventListener("keydown", keyboard);
  });

  return <>
    <div className="speaking-actions" role="group" aria-label="句子来源">
      <Button size="sm" variant="outline" disabled={!hasVideo} aria-pressed={source === "video"} onClick={() => changeSource("video")}>我的视频原句</Button>
      <Button size="sm" variant="outline" aria-pressed={source === "passage"} onClick={() => changeSource("passage")}>分级阅读句子</Button>
      <label className="speaking-checkbox"><input type="checkbox" checked={hide} onChange={event => {
        setHide(event.target.checked);
        setRevealed(false);
        writeSpeakingPref("speakingHide", event.target.checked ? "1" : "0");
      }} />先不看原文</label>
    </div>
    {loading ? <p role="status">正在挑句子…</p> : error ? <Notice kind="error" retry={() => setReload(value => value + 1)}>{error}</Notice> :
      !sentence ? <div>
        <EmptyState title="没有可跟读的句子" detail="导入有字幕的视频，或先缓存外刊正文。" />
        <Button size="sm" variant="outline" onClick={() => setReload(value => value + 1)}>重新加载</Button>
      </div> :
        <article className="speaking-sheet">
          <p className="speaking-meta">{sentence.source === "video" ? "视频原句" : "分级阅读"} · {sentence.title}</p>
          {hide && !revealed ? <Button className="speaking-reveal" size="sm" variant="outline" onClick={() => setRevealed(true)}>显示原文</Button>
            : <p className="speaking-prompt" lang="en">{sentence.text}</p>}
          {!hide && sentence.zh && <p className="speaking-translation">{sentence.zh}</p>}
          <div className="speaking-actions">
            <Button size="sm" variant="outline" disabled={busy} onClick={listen}>听原句 <kbd>R</kbd></Button>
            <RecordButton recorder={recorder} label={blob ? "再读一遍" : "开始跟读"} action={toggle} />
            <Button size="sm" variant="outline" disabled={!blob || busy} onClick={() => blob && audio.blob(blob)}>我的录音</Button>
            <Button size="sm" variant="outline" onClick={next}>下一句 <kbd>→</kbd></Button>
          </div>
          <RecordingStatus recorder={recorder} limit={LIMIT} />
          {audio.error && <p role="alert">{audio.error}</p>}
          {result && <ShadowResult {...result} />}
        </article>}
    <p className="speaking-meta">空格开始或停止跟读，最长录 30 秒。分数按 ASR 识别文本与原句的词级匹配计算。</p>
  </>;
}
