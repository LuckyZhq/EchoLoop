import { useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { post } from "@/lib/api";
import { DeliveryStats, SpeakingFeedback } from "./SpeakingFeedback";
import { OutputTargets, useOutputTargets } from "@/features/output/OutputTargets";
import { RecordButton, RecordingStatus, recordingActive } from "./RecordingControls";
import { useAudioRecorder } from "./useAudioRecorder";
import { useSpeakingAudio } from "./useSpeakingAudio";
import { answerLimit, followUp, questionText, randomQuestion, readSpeakingPref, recognize, writeSpeakingPref } from "./utils";
import type { Exam, Part, Question, Recognition, SpeakingInfo, TestEntry } from "./types";

interface Answer extends Recognition {
  question: string;
  part: Part;
  mode: Exam;
  targetWords: string[];
}
const parts = [1, 2, 3] as const;
const labels = {
  cet6: ["自我介绍与问答", "话题陈述（1.5 分钟）", "深入问答"],
  ielts: ["日常问答", "个人陈述", "深入讨论"],
};

export function SpeakingTestPanel({ active, info, onSaved }: { active: boolean; info: SpeakingInfo; onSaved: () => void }) {
  const [exam, setExam] = useState<Exam>(() => readSpeakingPref("speakingMode", info.track === "ielts" ? "ielts" : "cet6") === "ielts" ? "ielts" : "cet6");
  const [part, setPart] = useState<Part>(1);
  const [question, setQuestion] = useState(() => randomQuestion(info.questions, exam, 1));
  const [notes, setNotes] = useState("");
  const [prepSeconds, setPrepSeconds] = useState<number | null>(null);
  const [backgroundNotice, setBackgroundNotice] = useState("");
  const [clip, setClip] = useState<Blob | null>(null);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [feedback, setFeedback] = useState<TestEntry | null>(null);
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [feedbackError, setFeedbackError] = useState("");
  const prep = useRef<number | null>(null);
  const prepTargets = useRef<string[]>([]);
  const revision = useRef(0);
  const notesField = useRef<HTMLTextAreaElement>(null);
  const submitted = useRef(new Set<string>());
  const recorder = useAudioRecorder();
  const audio = useSpeakingAudio();
  const targets = useOutputTargets();
  const busy = recordingActive(recorder.phase);
  const { cancel } = recorder;
  const { stop: stopAudio } = audio;

  function clearPrep() {
    if (prep.current !== null) window.clearInterval(prep.current);
    prep.current = null;
  }

  useLayoutEffect(() => {
    const pagehide = () => { clearPrep(); setPrepSeconds(null); };
    window.addEventListener("pagehide", pagehide);
    return () => {
      window.removeEventListener("pagehide", pagehide);
      clearPrep();
      revision.current++;
    };
  }, []);

  useLayoutEffect(() => {
    const onHide = () => {
      if (document.visibilityState !== "hidden" || prep.current === null) return;
      window.clearInterval(prep.current);
      prep.current = null;
      setPrepSeconds(null);
      setBackgroundNotice("页面切到后台，准备已取消。请回到页面重新开始。");
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, []);

  useLayoutEffect(() => {
    if (!active) { clearPrep(); setPrepSeconds(null); cancel(); stopAudio(); }
  }, [active, cancel, stopAudio]);

  function reset() {
    revision.current++;
    clearPrep();
    setPrepSeconds(null);
    recorder.cancel();
    audio.stop();
    setNotes("");
    setClip(null);
    setAnswer(null);
    setFeedback(null);
    setFeedbackBusy(false);
    setFeedbackError("");
    setBackgroundNotice("");
    prepTargets.current = [];
  }
  function selectQuestion(next: Question | null, mode: Exam, nextPart: Part) {
    reset();
    setExam(mode);
    setPart(nextPart);
    setQuestion(next);
  }
  function newQuestion(mode: Exam, nextPart: Part) {
    selectQuestion(randomQuestion(info.questions, mode, nextPart), mode, nextPart);
  }
  function next() {
    if (question && question.part !== 2 && question.index + 1 < question.list.length) {
      selectQuestion({ ...question, index: question.index + 1 }, exam, part);
    } else newQuestion(exam, part);
  }

  function startAnswer(item: Question, words: string[]) {
    clearPrep();
    setPrepSeconds(null);
    setBackgroundNotice("");
    audio.stop();
    revision.current++;
    setClip(null);
    setAnswer(null);
    setFeedback(null);
    setFeedbackBusy(false);
    setFeedbackError("");
    const text = questionText(item);
    const run = revision.current;
    void recorder.start(answerLimit(item), async (value, signal) => {
      setClip(value);
      const recognized = await recognize(value, signal);
      if (signal.aborted || revision.current !== run) return;
      setAnswer({ ...recognized, question: text, part: item.part, mode: item.exam, targetWords: words });
    });
  }

  function record() {
    if (recorder.phase === "recording" || recorder.phase === "requesting") { recorder.stop(); return; }
    if (!question || busy || !recorder.supported) return;
    const selected = [...targets.selected];
    if (question.part !== 2 || prep.current !== null) {
      startAnswer(question, prep.current !== null ? prepTargets.current : selected);
      return;
    }
    audio.stop();
    prepTargets.current = selected;
    setPrepSeconds(60);
    notesField.current?.focus({ preventScroll: true });
    const deadline = performance.now() + 60000;
    const run = revision.current;
    const original = question;
    prep.current = window.setInterval(() => {
      if (prep.current === null || revision.current !== run) return;
      const seconds = Math.max(0, Math.ceil((deadline - performance.now()) / 1000));
      if (seconds === 0) startAnswer(original, selected);
      else setPrepSeconds(seconds);
    }, 150);
  }

  async function getFeedback() {
    if (!answer || submitted.current.has(answer.rec) || feedbackBusy || feedback) return;
    const original = answer;
    const run = revision.current;
    submitted.current.add(original.rec);
    setFeedbackBusy(true);
    setFeedbackError("");
    try {
      const entry = await post<TestEntry>("/api/speaking/feedback", {
        part: original.part, mode: original.mode, question: original.question, transcript: original.text,
        stats: original.stats, rec: original.rec, targetWords: original.targetWords,
      });
      onSaved();
      if (run === revision.current) setFeedback(entry);
    } catch (reason) {
      submitted.current.delete(original.rec);
      if (run === revision.current) setFeedbackError((reason as Error).message);
    } finally {
      if (run === revision.current) setFeedbackBusy(false);
    }
  }

  const related = question?.part === 2 ? followUp(question) : null;
  const preparing = prepSeconds !== null;
  const recordLabel = preparing ? "现在开始说" : question?.part === 2 ? "开始准备（1 分钟）" : clip ? "重新回答" : "开始回答";
  return <>
    {backgroundNotice && <p className="speaking-error" role="alert">{backgroundNotice}</p>}
    <div className="speaking-actions" role="group" aria-label="模考标准">
      {(["cet6", "ielts"] as const).map(mode => <Button key={mode} size="sm" variant="outline" aria-pressed={mode === exam}
        disabled={mode === "cet6" && !info.questions.cet6} onClick={() => {
          if (mode === exam) return;
          writeSpeakingPref("speakingMode", mode);
          newQuestion(mode, part);
        }}>{mode === "cet6" ? "六级口语（CET-SET6）" : "雅思口语（IELTS）"}</Button>)}
    </div>
    <div className="speaking-actions" role="group" aria-label="口语部分">
      {parts.map(value => <Button key={value} size="sm" variant="outline" aria-pressed={value === part}
        onClick={() => newQuestion(exam, value)}>Part {value} · {labels[exam][value - 1]}</Button>)}
    </div>
    <OutputTargets targets={targets} locked={busy || preparing} />
    {!question ? <p role="status">当前部分暂无可练习的题目。</p> : <article className="speaking-sheet">
      {question.part === 2 ? <>
        <p className="speaking-meta">Part 2 · 准备 1 分钟，{question.exam === "cet6" ? "陈述约 1.5 分钟" : "回答 1–2 分钟"}</p>
        <div className="speaking-cue-card" lang="en"><strong className="speaking-prompt">{question.card.card}</strong>
          <p>{question.exam === "cet6" ? "Key points:" : "You should say:"}</p>
          <ul>{question.card.points.map((point, i) => <li key={i}>{point}</li>)}</ul><p>{question.card.explain}</p>
        </div>
        <label className="speaking-notes">准备笔记
          <textarea ref={notesField} rows={4} value={notes} onChange={event => setNotes(event.target.value)} placeholder="准备时间里可以记几个关键词" />
        </label>
      </> : <>
        <p className="speaking-meta">Part {question.part} · {question.topic} · 第 {question.index + 1} / {question.list.length} 题
          · 建议 {question.part === 1 ? "20–40" : "40–90"} 秒</p>
        <p className="speaking-prompt" lang="en">{questionText(question)}</p>
      </>}
      <div className="speaking-actions">
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void audio.speak(questionText(question))}>听题目</Button>
        <RecordButton recorder={recorder} label={recordLabel} action={record} />
        <Button size="sm" variant="outline" disabled={!clip || busy} onClick={() => clip && audio.blob(clip)}>我的回答</Button>
        <Button size="sm" variant="outline" onClick={next}>{question.part === 2 ? "换一题" : question.index + 1 < question.list.length ? "下一题" : "换一组"}</Button>
      </div>
      {preparing && <p className="speaking-timer"><span role="status">准备中</span> · 剩余 {prepSeconds} 秒</p>}
      <RecordingStatus recorder={recorder} limit={answerLimit(question)} />
      {audio.error && <p role="alert">{audio.error}</p>}
      {answer && <section className="speaking-result" aria-label="你的回答">
        <h3>你的回答</h3>
        <p className="speaking-transcript" lang="en">{answer.text || "（没有识别到英文）"}</p>
        <DeliveryStats data={answer.stats} />
        <div className="speaking-actions">
          {info.hasApi ? !feedback && <Button size="sm" disabled={feedbackBusy || answer.stats.words < 3}
            onClick={() => void getFeedback()}>{feedbackBusy ? "正在评分…" : "AI 评分和修改建议"}</Button>
            : <p className="speaking-meta">AI 评分需要先<a className="text-link" href="#/settings/services">配置 API</a>。</p>}
          {related && <Button size="sm" variant="outline" onClick={() => selectQuestion(related, exam, 3)}>接着练这个话题的 Part 3</Button>}
        </div>
        {feedbackBusy && <p role="status">正在生成评分和修改建议…</p>}
        {feedbackError && <p className="speaking-error" role="alert">{feedbackError}</p>}
        {feedback && <SpeakingFeedback entry={feedback} onSample={text => void audio.speak(text)} />}
      </section>}
    </article>}
  </>;
}
