import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardContent } from "@/components/ui/card";
import { api, legacyUrl, routeUrl } from "@/lib/api";

interface Day { date?: string; listenMin?: number; readMin?: number; dictate?: number; review?: number; new?: number }
interface Task { label: string; href: string; unit: string; done: number; goal: number | null; left?: number; complete: boolean; note?: string }
interface Plan { stage?: { name: string }; streak?: number; history?: Day[]; tasks?: Task[]; goal?: { reason?: { daysLeft?: number | null; current?: number | null; target?: number | null } } }
interface Home { reviewDue: number; mistakes: number; words: number; phrases: number }
interface Profile { current?: number | null; target?: number | null; vocabSize?: number | null; mature?: unknown[] }
interface RecentItem { title: string; href: string; percent?: number; author?: string; chapterTitle?: string; kind?: string; completedChapters?: number; totalChapters?: number }
interface Recent { video: RecentItem | null; reading: RecentItem | null }
type Dashboard = { plan: Plan; home: Home; profile: Profile; recent: Recent };

const endpoints = { plan: "/api/plan?days=182", home: "/api/home", profile: "/api/profile", recent: "/api/home/recent" } as const;
const minutes = (value: number) => value > 0 && value < 1 ? Math.round(value * 10) / 10 : Math.round(value);
const pct = (value?: number) => Math.min(100, Math.max(0, Number(value) || 0));

function Progress({ value, label }: { value: number; label: string }) {
  return <div role="progressbar" aria-label={label} aria-valuenow={Math.round(pct(value))} aria-valuemin={0} aria-valuemax={100} className="progress-track"><div style={{ width: pct(value) + "%" }} /></div>;
}

function ContinueItem({ item, reading }: { item: RecentItem | null; reading: boolean }) {
  const title = reading ? "文章精读" : "视频精听";
  return <Card className="gap-3 py-4"><CardHeader><p className="text-xs text-muted-foreground">{title}</p><h3 className="text-lg font-semibold" dir="auto">{item?.title ?? (reading ? "还没有阅读记录" : "还没有观看记录")}</h3></CardHeader><CardContent className="space-y-3">
    {item ? <><p className="text-sm text-muted-foreground">{[item.author, item.chapterTitle, item.kind === "book" ? `已读 ${item.completedChapters ?? 0} / ${item.totalChapters ?? 0} 章` : null].filter(Boolean).join(" · ")}</p><Progress value={pct(item.percent)} label={title + " 进度"} /><p className="text-xs text-muted-foreground">{pct(item.percent)}%</p></> : <p className="text-sm text-muted-foreground">{reading ? "浏览外刊、导入 EPUB 或自定义文章。" : "导入英文视频，开始双语字幕与听写练习。"}</p>}
    <Button asChild size="sm" variant="outline"><a href={routeUrl(item?.href ?? (reading ? "/reading" : "/listening"))}>{item ? (reading ? "继续阅读" : "继续精听") : (reading ? "浏览阅读材料" : "导入视频")}</a></Button>
  </CardContent></Card>;
}

export function HomePage() {
  const [data, setData] = useState<Partial<Dashboard>>({});
  const [errors, setErrors] = useState<string[]>([]);
  const [pending, setPending] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const refresh = () => setRevision(value => value + 1);
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setPending(true);
    setErrors([]);
    const fetchOne = async <K extends keyof Dashboard>(key: K): Promise<[K, Dashboard[K]]> => [key, await api<Dashboard[K]>(endpoints[key], { signal: controller.signal })];
    Promise.allSettled((Object.keys(endpoints) as (keyof Dashboard)[]).map(fetchOne)).then(results => {
      if (controller.signal.aborted) return;
      setData(Object.fromEntries(results.filter(result => result.status === "fulfilled").map(result => result.value)));
      setErrors(results.flatMap((result, index) => result.status === "rejected" ? [`${Object.keys(endpoints)[index]}：${String(result.reason?.message ?? result.reason)}`] : []));
      setPending(false);
    });
    return () => controller.abort();
  }, [revision]);
  const { plan, home, profile, recent } = data;
  const today = plan?.history?.at(-1);
  const active = (day: Day) => !!((day.listenMin ?? 0) + (day.readMin ?? 0) + (day.dictate ?? 0) + (day.review ?? 0) + (day.new ?? 0));
  const daysLeft = plan?.goal?.reason?.daysLeft;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "早安" : hour < 18 ? "下午好" : "晚上好";
  let tasks = plan?.tasks ?? [];
  if (plan && profile && (profile.current === null || profile.current === undefined)) {
    const listen = Math.round(today?.listenMin ?? 0), reading = Math.round(today?.readMin ?? 0);
    tasks = [
      { label: "精听视频", href: "/listening", unit: "分钟", done: listen, goal: 15, complete: listen >= 15 },
      { label: "精读文章", href: "/reading", unit: "分钟", done: reading, goal: 10, complete: reading >= 10 },
      { label: "完成 5 分钟水平测试", href: "/goals", unit: "项", done: 0, goal: 1, complete: false },
    ];
  }
  const withUnit = (value: number, unit: string) => `${value} ${unit}`;
  const metrics: [string, string][] = [
    ["连续学习", plan?.streak === undefined ? "—" : withUnit(plan.streak, "天")],
    ["今日学习", plan ? withUnit(minutes((today?.listenMin ?? 0) + (today?.readMin ?? 0)), "分钟") : "—"],
    ["待复习", home ? withUnit(home.reviewDue, "个") : "—"],
    [profile?.vocabSize != null ? "估算词汇量" : "已记牢词汇", profile ? withUnit(profile.vocabSize ?? profile.mature?.length ?? 0, "词") : "—"],
  ];
  return <div className="space-y-7" data-testid="modern-home" lang="zh-CN">
    <header className="flex flex-wrap justify-between gap-4 items-start"><div><p className="font-hand text-lg text-muted-foreground">学习手记</p><h1 className="text-3xl font-semibold tracking-tight">{greeting}，继续学习</h1><p className="mt-2 text-sm text-muted-foreground">{plan?.stage?.name ? `阶段：${plan.stage.name}` : "学习工作台"}{profile?.current != null || profile?.target != null ? <> · <bdi dir="ltr">{profile?.current ?? "未测"} 分 → {profile?.target ?? "未设置"} 分</bdi></> : ""}{daysLeft != null ? ` · ${daysLeft > 0 ? `距考试 ${daysLeft} 天` : "考试日已过"}` : ""}</p></div><Button asChild variant="outline" size="sm"><a href={routeUrl("/goals")}>我的目标</a></Button></header>
    {pending && <p role="status" className="text-sm text-muted-foreground">正在读取学习数据…</p>}
    {errors.length > 0 && <div role="alert" className="error-note"><p>部分学习数据未能加载，未将缺失数据视为零。</p><ul className="mt-1 text-xs">{errors.map(error => <li key={error}>{error}</li>)}</ul><Button size="sm" variant="outline" onClick={() => setRevision(value => value + 1)}>重试</Button></div>}
    <div className="metric-grid">{metrics.map(([label, value]) => <div key={label} className="metric-item"><p className="text-sm text-muted-foreground">{label}</p><strong className="text-2xl font-semibold" data-metric={label}>{value}</strong></div>)}</div>
    <section aria-label="继续学习"><h2 className="section-title">继续学习</h2>{recent ? <div className="grid gap-3 md:grid-cols-2"><ContinueItem item={recent.video} reading={false} /><ContinueItem item={recent.reading} reading /></div> : <p className="text-sm text-muted-foreground">{pending ? "正在加载…" : "最近学习记录不可用"}</p>}</section>
    <section aria-label="每日任务"><h2 className="section-title">每日任务</h2>{tasks.length ? <div className="task-list">{tasks.map((task, index) => {
      const value = task.goal === null ? (task.complete ? 100 : 100 * task.done / Math.max(1, task.done + (task.left ?? 0))) : 100 * task.done / Math.max(1, task.goal);
      const amount = task.goal === null ? (task.left ? `还剩 ${task.left} ${task.unit}` : "都复习完了") : `${task.done} / ${task.goal} ${task.unit}`;
      return <a key={index} className="task-row" href={routeUrl(task.href)}><span aria-hidden="true" className="task-check">{task.complete ? "✓" : "○"}</span><span>{task.label}{task.note && <small className="block text-xs text-muted-foreground">{task.note}</small>}</span><Progress value={value} label={task.label} /><span className="text-xs text-muted-foreground"><bdi dir="ltr">{amount}</bdi></span></a>;
    })}</div> : <p className="text-sm text-muted-foreground">{pending ? "正在加载…" : plan ? "暂无任务，前往我的目标设置。" : "任务数据不可用"}</p>}</section>
    {plan?.history?.length ? <section aria-label="学习记录"><h2 className="section-title">近半年学习记录</h2><div className="heatmap" role="list" aria-label="每日学习活动">{plan.history.map((day, index) => <span role="listitem" className={active(day) ? "heat-cell active" : "heat-cell"} key={day.date ?? index} title={`${day.date ?? ""} · 精听 ${minutes(day.listenMin ?? 0)} 分钟 · 精读 ${minutes(day.readMin ?? 0)} 分钟`} />)}</div><p className="mt-2 text-xs text-muted-foreground">颜色表示当天有学习活动，悬停查看时长。</p></section> : null}
    <section><h2 className="section-title">学习工具</h2><div className="flex flex-wrap gap-2">{([["错句本", "/mistakes"], ["口语练习", "/speaking"], ["写作与翻译", "/writing"], ["词书", "/wordbook"], ["生词本", "/vocab"], ["复习", "/review"]] as [string, string][]).map(([label, path]) => <Button key={path} asChild variant="outline" size="sm"><a href={routeUrl(path)}>{label}</a></Button>)}</div></section>
  </div>;
}
