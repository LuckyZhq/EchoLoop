import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Notice, PageHeader } from "@/components/ui/page";
import { api, post } from "@/lib/api";
import { speak } from "@/lib/legacy";

type Track = "cet4" | "cet6" | "ielts" | "general";
type Phase = "loading" | "intro" | "passage" | "check" | "result";

interface TestRecord { at: number; vocabSize: number; band: number; cet?: number }
interface Profile {
  track: Track;
  current: number | null;
  target: number | null;
  vocabSize: number | null;
  tests: TestRecord[];
  examDate: string | null;
  stage: string;
  quotas: Record<string, number>;
  known?: string[];
  bandVocab: Record<string, number>;
  cetVocab: Record<string, number>;
  markRange?: { lo: number; hi: number; perCue: number };
}
interface Stage {
  id: string;
  name: string;
  from: number;
  focus: string;
  speed: number;
  zh: boolean;
  gloss: boolean;
  newWords: number;
  listenMin: number;
  dictation: number;
  readMin: number;
}
interface Goal {
  track: Track;
  stage: Stage;
  stageMode: "auto" | "manual";
  autoStage: string;
  stages: Stage[];
  reason: { current: number | null; target: number | null; bandGap: number | null; daysLeft: number | null; examDate: string | null };
  quota: Record<"newWords" | "listenMin" | "dictation" | "readMin", number>;
  recommended: Record<"newWords" | "listenMin" | "dictation" | "readMin", number>;
  overrides: Record<string, number>;
  newWords: { count: number; gap: number | null; daysLeft: number | null; needed: number | null; daysAtThisPace: number | null };
  markRange: { lo: number; hi: number; perCue: number };
}
interface PlanTask { id: string; label: string; href: string; unit: string; done: number; goal: number | null; left?: number; complete: boolean; note?: string }
interface Day { date: string; listenMin: number; readMin: number; dictate: number; review: number; new: number }
interface Plan {
  stage: Stage;
  stages: Stage[];
  goal: Goal;
  tasks: PlanTask[];
  streak: number;
  examDate: string | null;
  history: Day[];
}
interface PassageWord { id: string; s: number; e: number; en: string }
interface Passage { title: string; level: string; text: string; words: PassageWord[] }
interface Question { id: string; en: string; options: string[]; answer: number }
interface BandResult { from: number; to: number; known: number }
interface PlacementResult {
  vocabSize: number;
  band: number;
  cet?: number;
  bands: BandResult[];
  unknownWords: [string, string, string?][];
  profile: Profile;
}

const QUOTA_ROWS = [
  ["newWords", "每天新词", "个"],
  ["listenMin", "精听", "分钟"],
  ["dictation", "听写", "句"],
  ["readMin", "精读", "分钟"],
] as const;

function trackLabel(track: Track) {
  return ({ cet6: "大学英语六级（CET-6）", cet4: "大学英语四级（CET-4）", ielts: "雅思（IELTS）", general: "通用英语提升" })[track];
}

function scoreOptions(track: Track, profile: Profile) {
  const table = track === "ielts" ? profile.bandVocab : profile.cetVocab;
  return Object.keys(table).map(Number).sort((a, b) => a - b).map(String);
}

function stageReason(goal: Goal) {
  const auto = goal.stages.find(stage => stage.id === goal.autoStage);
  if (!auto) return "";
  const next = goal.stages[goal.stages.indexOf(auto) + 1];
  const bands = next ? `${auto.from}–${next.from} 分` : `${auto.from} 分以上`;
  const fallback = goal.track === "ielts" ? "5.5" : goal.track === "cet4" ? "350" : "425";
  const parts = [goal.reason.current == null
    ? `还没有设置现在的水平，先按 ${fallback} 分算：「${auto.name}」阶段（${bands}）`
    : `现在 ${goal.reason.current} 分 →「${auto.name}」阶段（${bands}）`];
  if (goal.reason.bandGap != null) parts.push(goal.reason.bandGap > 0 ? `距目标还差 ${goal.reason.bandGap} 分` : "已经达到目标分数");
  if (goal.reason.daysLeft != null) parts.push(goal.reason.daysLeft > 0 ? `离考试还剩 ${goal.reason.daysLeft} 天` : "考试日期已经过了");
  if (goal.stageMode === "manual") parts.push(`现在手动用「${goal.stage.name}」阶段，选「自动」可恢复`);
  return parts.join(" · ");
}

function niceMax(value: number) {
  const step = 10 ** Math.floor(Math.log10(Math.max(1, value)));
  return Math.ceil(value / step) * step || 1;
}

function VocabularyChart({ tests }: { tests: TestRecord[] }) {
  if (tests.length < 2) return null;
  const width = 640, height = 200, left = 46, right = 16, top = 16, bottom = 30;
  const values = tests.map(test => test.vocabSize);
  const max = niceMax(Math.max(...values));
  const x = (index: number) => left + index * (width - left - right) / Math.max(1, tests.length - 1);
  const y = (value: number) => height - bottom - value / max * (height - top - bottom);
  const points = values.map((value, index) => `${x(index)},${y(value)}`).join(" ");
  return <div className="viz">
    <div className="viz-title">词汇量变化（每次测试）</div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="历次水平测试的估算词汇量">
      {[0, max / 2, max].map((value, index) => <g key={index}><line className="viz-grid" x1={left} x2={width - right} y1={y(value)} y2={y(value)} /><text className="viz-axis" x={left - 6} y={y(value) + 4} textAnchor="end">{Math.round(value)}</text></g>)}
      <polyline className="viz-line" points={points} />
      {tests.map((test, index) => <circle key={test.at} className="viz-point" cx={x(index)} cy={y(test.vocabSize)} r="4"><title>{new Date(test.at * 1000).toLocaleDateString("zh-CN")} · {test.vocabSize} 词</title></circle>)}
    </svg>
  </div>;
}

function TimeChart({ days }: { days: Day[] }) {
  if (!days.some(day => day.listenMin || day.readMin || day.dictate || day.review)) return null;
  const width = 640, height = 200, left = 46, right = 16, top = 16, bottom = 30;
  const maxValue = niceMax(Math.max(...days.map(day => (day.listenMin || 0) + (day.readMin || 0))));
  const barWidth = Math.max(2, (width - left - right) / Math.max(1, days.length) - 2);
  const y = (value: number) => height - bottom - value / maxValue * (height - top - bottom);
  return <div className="viz">
    <div className="viz-title">每天学习时间（分钟，最近 30 天）</div>
    <div className="viz-legend"><span><i className="viz-key s1" />精听</span><span><i className="viz-key s2" />精读</span></div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="最近 30 天每天的精听和精读分钟数">
      {[0, maxValue / 2, maxValue].map((value, index) => <g key={index}><line className="viz-grid" x1={left} x2={width - right} y1={y(value)} y2={y(value)} /><text className="viz-axis" x={left - 6} y={y(value) + 4} textAnchor="end">{Math.round(value)}</text></g>)}
      {days.map((day, index) => {
        const base = y(0);
        const listen = y(day.listenMin || 0);
        const read = y((day.listenMin || 0) + (day.readMin || 0));
        const cx = left + index * (width - left - right) / Math.max(1, days.length);
        return <g key={day.date}><rect className="viz-bar s1" x={cx} y={listen} width={barWidth} height={Math.max(0, base - listen)} /><rect className="viz-bar s2" x={cx} y={read} width={barWidth} height={Math.max(0, listen - read)}><title>{day.date} · 精听 {day.listenMin || 0} 分钟 · 精读 {day.readMin || 0} 分钟 · 听写 {day.dictate || 0} 句 · 复习 {day.review || 0} 次 · 新词 {day.new || 0} 个</title></rect></g>;
      })}
    </svg>
  </div>;
}

export function GoalsPage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState("");
  const [flash, setFlash] = useState("");
  const [busy, setBusy] = useState(false);
  const [passages, setPassages] = useState<Passage[]>([]);
  const [step, setStep] = useState(0);
  const [unknown, setUnknown] = useState<Set<string>>(new Set());
  const [questions, setQuestions] = useState<Question[]>([]);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [lastResult, setLastResult] = useState<PlacementResult | null>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setPhase("loading");
    setError("");
    Promise.all([
      api<Profile>("/api/profile", { signal: controller.signal }),
      api<Plan>("/api/plan?days=30", { signal: controller.signal }),
    ]).then(([nextProfile, nextPlan]) => {
      if (controller.signal.aborted) return;
      setProfile(nextProfile);
      setPlan(nextPlan);
      setPhase((nextProfile.tests || []).length || nextProfile.current !== null ? "result" : "intro");
    }).catch((reason: Error) => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [revision]);

  async function reloadPlan() {
    try {
      setPlan(await api<Plan>("/api/plan?days=30"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }

  async function saveGoal(changes: Record<string, unknown>) {
    setBusy(true);
    setError("");
    try {
      const next = await post<Profile>("/api/profile", changes);
      setProfile(next);
      setFlash("已保存");
      await reloadPlan();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  async function startTest() {
    setBusy(true);
    setError("");
    try {
      if (!passages.length) {
        const data = await api<{ passages: Passage[] }>("/api/placement");
        setPassages(data.passages);
      }
      setStep(0);
      setUnknown(new Set());
      setQuestions([]);
      setAnswers({});
      setLastResult(null);
      setPhase("passage");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  async function advance(nextUnknown = unknown) {
    if (step < passages.length - 1) {
      setStep(value => value + 1);
      return;
    }
    setBusy(true);
    try {
      const data = await post<{ questions: Question[] }>("/api/placement/check", { unknown: [...nextUnknown] });
      setUnknown(nextUnknown);
      setQuestions(data.questions);
      setAnswers({});
      if (data.questions.length) setPhase("check");
      else await finish(nextUnknown, [], []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  function markThisPassageUnknown() {
    const next = new Set(unknown);
    passages[step]?.words.forEach(word => next.add(word.id));
    setUnknown(next);
    void advance(next);
  }

  async function finish(currentUnknown = unknown, wrong: string[] = [], checked: string[] = []) {
    setBusy(true);
    try {
      const result = await post<PlacementResult>("/api/placement/result", { unknown: [...currentUnknown], wrong, checked });
      setLastResult(result);
      setProfile(result.profile);
      setUnknown(currentUnknown);
      setPhase("result");
      setFlash("测试结果已保存");
      await reloadPlan();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  function submitCheck() {
    const wrong: string[] = [];
    const checked = questions.map(question => question.id);
    questions.forEach((question, index) => {
      if (answers[index] !== question.answer) wrong.push(question.id);
    });
    void finish(unknown, wrong, checked);
  }

  async function saveUnknownWords() {
    if (!lastResult) return;
    setBusy(true);
    try {
      const byEn = new Map(lastResult.unknownWords.map(([en, zh, phonetic]) => [en, { zh, phonetic }]));
      let saved = 0;
      for (const passage of passages) {
        for (const word of passage.words) {
          if (!unknown.has(word.id) || !byEn.has(word.en)) continue;
          const start = Math.max(passage.text.lastIndexOf(". ", word.s) + 2, 0);
          const endDot = passage.text.indexOf(". ", word.e);
          const sentence = passage.text.slice(start === 1 ? 0 : start, endDot < 0 ? undefined : endDot + 1);
          const offset = start === 1 ? 0 : start;
          const info = byEn.get(word.en)!;
          byEn.delete(word.en);
          await post("/api/vocab", {
            type: "word", en: word.en, zh: info.zh, phonetic: info.phonetic,
            sentence, spans: [[word.s - offset, word.e - offset]], key: "w:" + word.en,
          });
          saved += 1;
        }
      }
      setFlash(`已加入 ${saved} 个词，去「今日复习」开始记`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  const quotaHint = useMemo(() => {
    if (!plan) return "";
    const quota = plan.goal.newWords;
    if (!quota.gap) return "";
    if (quota.daysLeft !== null && quota.daysLeft > 0) {
      return `距考试 ${quota.daysLeft} 天，离目标约差 ${quota.gap} 词，推荐每天 ${quota.count} 个新词${quota.needed != null && quota.needed > quota.count ? `（按天数需要 ${quota.needed} 个，已按上限安排）` : ""}。`;
    }
    if (quota.daysLeft !== null && quota.daysLeft <= 0) return "考试日期已经过了，可以改一个新的日期。";
    return `离目标约差 ${quota.gap} 词，按每天 ${quota.count} 个新词大约需要 ${quota.daysAtThisPace} 天。填上考试日期，会按剩余天数推荐每天的新词。`;
  }, [plan]);

  const options = profile ? scoreOptions(profile.track, profile) : [];
  const latestDay = plan?.history.at(-1);

  if (phase === "loading") return <div className="study-page"><PageHeader title="我的目标" /><p role="status" className="text-sm text-muted-foreground">正在读取学习档案…</p></div>;

  return <div className="study-page goals-page" data-testid="goals-page">
    <PageHeader title="我的目标" description="现在的水平、目标、阶段和每天学多少，都只在这里定。今日复习、词书、今天计划和视频里标出的难词都按这里的数字来。" />
    {error && <Notice kind="error" retry={() => setRevision(value => value + 1)}>{error}</Notice>}
    {flash && <Notice kind="success">{flash}</Notice>}

    {plan && profile?.current != null && <section className="plan-card" aria-labelledby="plan-title">
      <div className="plan-head">
        <div><h2 id="plan-title">今天的计划</h2><p>阶段：{plan.stage.name} · 现在 {profile.current} 分 → 目标 {profile.target ?? "未设置"} 分 · {plan.stage.focus}</p></div>
        <div className="plan-streak">{plan.streak ? <><b>{plan.streak}</b><span>天连续学习</span></> : <span>今天开始第 1 天</span>}</div>
      </div>
      <div className="plan-tasks">{plan.tasks.map(task => {
        const width = task.goal === null ? (task.complete ? 100 : Math.round(task.done / Math.max(1, task.done + (task.left ?? 0)) * 100)) : Math.min(100, Math.round(task.done / task.goal * 100));
        const amount = task.goal === null ? (task.left ? `还剩 ${task.left} ${task.unit}` : "都复习完了") : `${task.done} / ${task.goal} ${task.unit}`;
        return <a key={task.id} className={"plan-task" + (task.complete ? " complete" : "")} href={task.href}>
          <span className="plan-check" aria-hidden="true">{task.complete ? "✓" : ""}</span>
          <span className="plan-label">{task.label}{task.note && <small>{task.note}</small>}</span>
          <span className="plan-bar" aria-hidden="true"><i style={{ width: `${width}%` }} /></span>
          <span className="plan-amount">{amount}</span>
        </a>;
      })}</div>
    </section>}

    {phase === "intro" && <section className="level-panel">
      <h2>5 分钟词汇测试</h2>
      <ol className="level-steps">
        <li><b>读 3 篇短文</b>：从简单到难。遇到<strong>不认识或拿不准</strong>的词就点一下，标成红色。</li>
        <li><b>抽查几个词</b>：挑几个你没点的词问意思，免得高估。</li>
        <li><b>看结果</b>：估算词汇量和对应的考试分数（默认六级 710 分制），再选你的目标。</li>
      </ol>
      <p className="level-note">不用查词典，也别猜。按第一感觉标就行，越真实，标出来的词越合适。</p>
      <div className="level-actions"><Button disabled={busy} onClick={() => void startTest()}>开始测试</Button><Button variant="ghost" onClick={() => setPhase("result")}>跳过，直接选分数</Button></div>
    </section>}

    {phase === "passage" && passages[step] && <section className="level-panel">
      <div className="level-progress"><span>第 {step + 1} / {passages.length} 篇</span><span className="status-badge info">{passages[step].level}</span><span className="level-count">{unknown.size ? `已标 ${unknown.size} 个不认识` : ""}</span></div>
      <h2>{passages[step].title}</h2>
      <p className="level-hint">点击不认识的词（再点一次取消）。</p>
      <div className="level-text">{(() => {
        const passage = passages[step];
        const pieces: React.ReactNode[] = [];
        let cursor = 0;
        passage.words.forEach(word => {
          if (word.s > cursor) pieces.push(passage.text.slice(cursor, word.s));
          const marked = unknown.has(word.id);
          pieces.push(<button key={word.id} type="button" className={"lw" + (marked ? " unknown" : "")} aria-pressed={marked} onClick={() => {
            const next = new Set(unknown);
            if (next.has(word.id)) next.delete(word.id); else next.add(word.id);
            setUnknown(next);
          }}>{passage.text.slice(word.s, word.e)}</button>);
          cursor = word.e;
        });
        if (cursor < passage.text.length) pieces.push(passage.text.slice(cursor));
        return pieces;
      })()}</div>
      <div className="level-actions"><Button variant="ghost" disabled={busy} onClick={markThisPassageUnknown}>这篇大部分都不认识</Button><Button disabled={busy} onClick={() => void advance()}>{step < passages.length - 1 ? "下一篇 →" : "抽查一下 →"}</Button></div>
    </section>}

    {phase === "check" && <section className="level-panel">
      <h2>抽查几个你没点的词</h2>
      <p className="level-hint">选出意思。不确定就选「不认识」，不影响什么，只是让结果更准。</p>
      <form className="level-checks" onSubmit={event => { event.preventDefault(); submitCheck(); }}>
        {questions.map((question, index) => <fieldset className="level-q" key={question.id}>
          <legend><b>{question.en}</b> <Button type="button" variant="ghost" size="xs" aria-label={`朗读 ${question.en}`} onClick={() => void speak(question.en)}>发音</Button></legend>
          {[...question.options, "不认识"].map((option, optionIndex) => <label key={optionIndex}><input type="radio" name={`q${index}`} value={optionIndex < question.options.length ? optionIndex : -1} checked={answers[index] === (optionIndex < question.options.length ? optionIndex : -1)} onChange={() => setAnswers(values => ({ ...values, [index]: optionIndex < question.options.length ? optionIndex : -1 }))} /> {option}</label>)}
        </fieldset>)}
        <div className="level-actions"><Button type="submit" disabled={busy}>看结果</Button></div>
      </form>
    </section>}

    {phase === "result" && profile && <section className="level-panel">
      <div className="goal-grid">
        <section className="goal-block">
          <div className="level-sub"><h2>当前水平</h2><Button variant="outline" size="sm" disabled={busy} onClick={() => void startTest()}>重新测试</Button></div>
          <div className="level-result-top">{profile.vocabSize != null ? <><div><span className="level-label">估算词汇量</span><b className="level-big">{profile.vocabSize}</b><span className="level-unit">词</span></div><div><span className="level-label">词汇大约相当于</span><b className="level-big">{profile.current ?? "—"}</b><span className="level-unit">分</span></div></> : <div><span className="level-label">还没有测试</span><b className="level-big">—</b></div>}</div>
          {lastResult && <div className="level-bars">{lastResult.bands.map(band => <div className="level-bar" key={band.from}><span>{band.from / 1000}–{band.to / 1000}k</span><i><em style={{ width: `${Math.round(band.known * 100)}%` }} /></i><b>{Math.round(band.known * 100)}%</b></div>)}</div>}
          <p className="level-note">{profile.vocabSize != null ? "按词频从常用到生僻排列，看各段你认识多少。分数只按词汇量粗略换算，不是官方标准；听力、阅读、写作、翻译、口语还要另外练。" : "可以直接选分数，或者先做测试再来调整。"}</p>
          <label className="level-field"><span>现在的水平</span><select className="btn" value={profile.current ?? ""} disabled={busy} onChange={event => void saveGoal({ current: event.target.value === "" ? null : event.target.value, vocabSize: null })}><option value="">未设置</option>{options.map(score => <option key={score} value={score}>{score} 分（约 {(profile.track === "ielts" ? profile.bandVocab : profile.cetVocab)[score]} 词）</option>)}</select></label>
        </section>

        <section className="goal-block">
          <h2>目标</h2>
          <label className="level-field"><span>备考方向</span><select className="btn" value={profile.track} disabled={busy} onChange={event => void saveGoal({ track: event.target.value })}>{(Object.keys({ cet6: 1, cet4: 1, ielts: 1, general: 1 }) as Track[]).map(track => <option key={track} value={track}>{trackLabel(track)}</option>)}</select></label>
          <label className="level-field"><span>目标分数</span><select className="btn" value={profile.target ?? ""} disabled={busy} onChange={event => void saveGoal({ target: event.target.value === "" ? null : event.target.value })}><option value="">未设置</option>{options.map(score => <option key={score} value={score}>{score} 分（约 {(profile.track === "ielts" ? profile.bandVocab : profile.cetVocab)[score]} 词）</option>)}</select></label>
          <label className="level-field"><span>考试日期（可不填）</span><input className="btn level-date" type="date" value={profile.examDate ?? ""} disabled={busy} onChange={event => void saveGoal({ examDate: event.target.value || null })} /></label>
          {plan && (profile.current != null || profile.target != null) && <p className="level-range">视频和文章里会标出<b>词频第 {Math.round(plan.goal.markRange.lo)}–{Math.round(plan.goal.markRange.hi)} 位</b>之间的词，每句最多 {plan.goal.markRange.perCue} 个；比这更常用的默认你认识，更生僻的暂时不标。</p>}
        </section>

        {plan && <section className="goal-block">
          <div className="level-sub"><h2>当前阶段</h2>{plan.goal.stageMode === "manual" && <span className="status-badge warn">手动</span>}</div>
          <label className="level-field"><span>阶段</span><select className="btn" value={plan.goal.stageMode === "manual" ? plan.goal.stage.id : "auto"} disabled={busy} onChange={event => void saveGoal({ stage: event.target.value })}><option value="auto">自动（{plan.goal.stages.find(stage => stage.id === plan.goal.autoStage)?.name}）</option>{plan.goal.stages.map(stage => <option key={stage.id} value={stage.id}>{stage.name}</option>)}</select></label>
          <p className="level-range">{stageReason(plan.goal)}</p>
          <p className="level-hint">{plan.goal.stage.focus}</p>
          <div className="level-presets"><div><span>播放速度</span><b>{plan.goal.stage.speed}×</b></div><div><span>中文</span><b>{plan.goal.stage.zh ? "默认显示" : "默认隐藏（按 C 显示）"}</b></div><div><span>逐词/短语释义</span><b>{plan.goal.stage.gloss ? "开" : "关"}</b></div></div>
          <Button variant="outline" size="sm" onClick={() => {
            try {
              localStorage.setItem("speed", String(plan.goal.stage.speed));
              localStorage.setItem("zh", plan.goal.stage.zh ? "1" : "0");
              localStorage.setItem("gloss", plan.goal.stage.gloss ? "1" : "0");
              setFlash(`已应用：${plan.goal.stage.speed}× · 中文${plan.goal.stage.zh ? "显示" : "隐藏"} · 释义${plan.goal.stage.gloss ? "开" : "关"}`);
            } catch {
              setError("浏览器不允许保存设置");
            }
          }}>应用这个阶段的播放设置</Button>
        </section>}

        {plan && <section className="goal-block">
          <h2>每日配额</h2>
          <div className="goal-quotas">{QUOTA_ROWS.map(([key, label, unit]) => {
            const manual = key in plan.goal.overrides;
            return <div className={"goal-quota" + (manual ? " manual" : "")} key={key}>
              <label htmlFor={`q-${key}`}>{label}</label>
              <span className="goal-quota-input"><input id={`q-${key}`} className="btn" type="number" min="1" step="1" defaultValue={plan.goal.quota[key]} key={`${key}-${plan.goal.quota[key]}`} disabled={busy} onBlur={event => {
                const value = Math.round(Number(event.target.value));
                if (!(value >= 1)) { event.target.value = String(plan.goal.quota[key]); setError("请填 1 以上的整数"); return; }
                if (value === plan.goal.recommended[key]) void saveGoal({ quotas: Object.fromEntries(Object.entries(plan.goal.overrides).filter(([name]) => name !== key)) });
                else void saveGoal({ quotas: { ...plan.goal.overrides, [key]: value } });
              }} /><span>{unit}</span></span>
              {manual ? <button type="button" className="linkbtn" disabled={busy} onClick={() => void saveGoal({ quotas: Object.fromEntries(Object.entries(plan.goal.overrides).filter(([name]) => name !== key)) })}>手动 · 恢复推荐 {plan.goal.recommended[key]}</button> : <small>推荐</small>}
            </div>;
          })}</div>
          {quotaHint && <p className="level-range">{quotaHint}</p>}
        </section>}
      </div>

      {(plan?.history.length || profile.tests.length >= 2) ? <div className="level-progress-charts"><div className="level-sub"><h3>进步曲线</h3></div><VocabularyChart tests={profile.tests} /><TimeChart days={plan?.history ?? []} />{plan && <p className="level-hint">最近 30 天：精听 {Math.round(plan.history.reduce((sum, day) => sum + (day.listenMin || 0), 0))} 分钟 · 精读 {Math.round(plan.history.reduce((sum, day) => sum + (day.readMin || 0), 0))} 分钟 · 听写 {plan.history.reduce((sum, day) => sum + (day.dictate || 0), 0)} 句 · 复习 {plan.history.reduce((sum, day) => sum + (day.review || 0), 0)} 次 · 新学 {plan.history.reduce((sum, day) => sum + (day.new || 0), 0)} 个词</p>}</div> : null}

      {lastResult?.unknownWords.length ? <div className="level-unknown"><div className="level-sub"><h3>这次标出的生词</h3><Button size="sm" variant="outline" disabled={busy} onClick={() => void saveUnknownWords()}>全部加入我的生词</Button></div><div className="level-chips">{lastResult.unknownWords.map(([en, zh]) => <span className="level-chip" title={zh} key={en}>{en}</span>)}</div></div> : null}

      {profile.known?.length ? <div className="level-known"><div className="level-sub"><h3>标为「认识」的词</h3><span className="level-hint">这些词不会再被标出。点 × 恢复。</span></div><div className="level-chips">{profile.known.map(en => <span className="level-chip" key={en}>{en}<button type="button" disabled={busy} aria-label={`恢复标出 ${en}`} onClick={async () => {
        try { setProfile(await post<Profile>("/api/known", { en, known: false })); } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
      }}>×</button></span>)}</div></div> : null}

      <div className="level-actions"><Button asChild><a href="#/listening">去视频精听</a></Button></div>
      {profile.tests.length ? <div className="level-history"><h3>测试记录</h3>{[...profile.tests].reverse().slice(0, 8).map(test => <div key={test.at}><span>{new Date(test.at * 1000).toLocaleDateString("zh-CN")}</span><span>约 {test.vocabSize} 词</span><span>{profile.track === "ielts" ? test.band : (test.cet ?? test.band)} 分</span></div>)}</div> : null}
    </section>}

    {latestDay && phase === "intro" && <p className="text-sm text-muted-foreground">今日已学习 {Math.round(latestDay.listenMin + latestDay.readMin)} 分钟。</p>}
  </div>;
}
