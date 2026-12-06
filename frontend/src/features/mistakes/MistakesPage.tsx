import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice, PageHeader } from "@/components/ui/page";
import { api, legacyUrl, routeUrl } from "@/lib/api";
import { DICT_PASS, dictationVerdict, fmtTime, gradeDictation, speak, type DictationResult } from "@/lib/legacy";

interface Mistake {
  videoId: string; title: string; i: number; text: string; zh?: string; start: number;
  clip?: { src: string; start: number; end: number } | null; score: number; best: number; tries: number;
  typed?: string; at: number; deleted?: boolean;
}
interface DrillState { open: boolean; typed: string; result?: DictationResult; saved?: { score: number; best: number; tries: number } }

const keyOf = (item: Mistake) => `${item.videoId}:${item.i}`;
const scoreTone = (score: number) => score >= DICT_PASS ? "good" : score >= 0.6 ? "mid" : "low";

export function MistakesPage() {
  const [items, setItems] = useState<Mistake[]>([]);
  const [cover, setCover] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [drills, setDrills] = useState<Record<string, DrillState>>({});
  const audio = useRef<HTMLAudioElement | null>(null);
  const clipEnd = useRef<number | null>(null);
  const inputs = useRef<Record<string, HTMLInputElement | null>>({});

  const load = async () => {
    setLoading(true); setError("");
    try { setItems(await api<Mistake[]>("/api/mistakes")); }
    catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setLoading(false); }
  };
  useEffect(() => {
    void load();
    const element = new Audio();
    audio.current = element;
    const onTime = () => { if (clipEnd.current !== null && element.currentTime >= clipEnd.current) { element.pause(); clipEnd.current = null; } };
    element.addEventListener("timeupdate", onTime);
    return () => { element.pause(); element.removeEventListener("timeupdate", onTime); audio.current = null; };
  }, []);
  const play = (item: Mistake, rate = 1) => {
    if (!item.clip || !audio.current) { void speak(item.text, rate * 0.95); return; }
    const element = audio.current;
    const go = () => { element.currentTime = item.clip!.start; clipEnd.current = item.clip!.end; element.playbackRate = rate; void element.play().catch(() => void speak(item.text, rate * 0.95)); };
    const source = legacyUrl(item.clip.src);
    if (!element.src.endsWith(item.clip.src)) { element.src = source; element.addEventListener("loadedmetadata", go, { once: true }); element.load(); }
    else go();
  };
  const toggleDrill = (item: Mistake) => {
    const key = keyOf(item);
    const wasOpen = drills[key]?.open;
    setDrills(state => Object.fromEntries(Object.entries(state).map(([id, value]) => [id, { ...value, open: false }])));
    if (!wasOpen) {
      setDrills(state => ({ ...state, [key]: { open: true, typed: "" } }));
      window.setTimeout(() => inputs.current[key]?.focus({ preventScroll: true }), 0);
      play(item);
    }
  };
  const check = async (item: Mistake) => {
    const key = keyOf(item);
    const state = drills[key];
    const typed = state?.typed.trim() || "";
    if (!typed) { setError("先写下听到的内容，按 ↑ 可以重听。"); return; }
    const result = gradeDictation(item.text, typed);
    setDrills(values => ({ ...values, [key]: { ...values[key], result, open: true } }));
    setError("");
    try {
      const saved = await api<{ score: number; best: number; tries: number }>(`/api/dictation/${encodeURIComponent(item.videoId)}`, { method: "POST", body: JSON.stringify({ i: item.i, score: result.score, typed }) });
      setDrills(values => ({ ...values, [key]: { ...values[key], saved } }));
      setItems(list => list.map(entry => keyOf(entry) === key ? { ...entry, score: saved.score, best: saved.best, tries: saved.tries, typed } : entry));
      if (result.score >= DICT_PASS) setNotice("已达到 90%，刷新后会自动移出错句本。");
    } catch { setError("成绩没有保存成功。"); }
  };
  const groups = useMemo(() => {
    const map = new Map<string, { title: string; deleted?: boolean; items: Mistake[] }>();
    items.forEach(item => { if (!map.has(item.videoId)) map.set(item.videoId, { title: item.title, deleted: item.deleted, items: [] }); map.get(item.videoId)!.items.push(item); });
    return [...map.entries()].map(([id, group]) => ({ id, ...group, items: group.items.sort((a, b) => a.i - b.i) }));
  }, [items]);
  return <div className={`page-stack mistakes-page${cover ? " cover-answers" : ""}`} data-testid="mistakes-page">
    <PageHeader title="错句本" description="听写低于 90% 的句子都在这里。可以直接重练，到 90% 以上后会自动移出。" actions={<label className="checkbox-label"><input type="checkbox" checked={cover} onChange={event => setCover(event.target.checked)} /> 遮住原文</label>} />
    {error && <Notice kind="error" retry={load}>{error}</Notice>}
    {notice && <Notice kind="success">{notice}</Notice>}
    {loading ? <p role="status" className="text-sm text-muted-foreground">正在读取错句本…</p> : groups.length ? groups.map(group => <section className="mistake-group" key={group.id}>
      <div className="section-heading"><h2>{group.title}</h2><span className="text-xs text-muted-foreground">{group.items.length} 句</span>{group.deleted ? <BadgeText>视频已删除 · 原声已保留</BadgeText> : <Button asChild size="xs" variant="outline"><a href={routeUrl(`/player/${encodeURIComponent(group.id)}?t=${group.items[0].start}&dictate=wrong`)}>在视频里重练这些错句</a></Button>}</div>
      <div className="mistake-list">{group.items.map(item => {
        const key = keyOf(item); const drill = drills[key];
        const score = drill?.saved?.score ?? item.score; const best = drill?.saved?.best ?? item.best; const tries = drill?.saved?.tries ?? item.tries;
        const passed = (drill?.result?.score ?? 0) >= DICT_PASS;
        return <article className={`mistake-item${drill?.open ? " drilling" : ""}${passed ? " passed" : ""}`} key={key}>
          <div className="mistake-body"><div className="mistake-meta"><span className={`score-pill ${scoreTone(score)}`}>{Math.round(score * 100)}%</span><span>{fmtTime(item.start)} · 练了 {tries} 次{best > score ? ` · 最好 ${Math.round(best * 100)}%` : ""}</span></div><p className="mistake-text">{item.text}</p>{item.zh && <p className="mistake-zh">{item.zh}</p>}{item.typed && <p className="mistake-typed">你写的：{item.typed}</p>}</div>
          <div className="mistake-actions"><Button size="xs" variant="outline" onClick={() => play(item)}>{item.clip ? "播放原声" : "朗读"}</Button><Button size="xs" variant="outline" onClick={() => toggleDrill(item)}>{drill?.open ? "收起重练" : "重练这句"}</Button>{!item.deleted && <Button asChild size="xs" variant="ghost"><a href={routeUrl(`/player/${encodeURIComponent(item.videoId)}?t=${item.start}`)}>视频上下文</a></Button>}</div>
          {drill?.open && <div className="mistake-drill"><form onSubmit={event => { event.preventDefault(); if (drill.result) { setDrills(values => ({ ...values, [key]: { ...values[key], typed: "", result: undefined, open: true } })); play(item); window.setTimeout(() => inputs.current[key]?.focus({ preventScroll: true }), 0); } else void check(item); }}><input ref={element => { inputs.current[key] = element; }} autoComplete="off" autoCapitalize="off" spellCheck={false} placeholder="听到什么就写什么，Enter 检查" value={drill.typed} onChange={event => setDrills(values => ({ ...values, [key]: { ...values[key], typed: event.target.value } }))} onKeyDown={event => { if (event.key === "ArrowUp") { event.preventDefault(); play(item); } else if (event.key === "Escape") setDrills(values => ({ ...values, [key]: { ...values[key], open: false } })); }} /><Button size="sm" type="submit">检查</Button></form><div className="dict-tools"><Button size="xs" variant="outline" onClick={() => play(item)}>再听一遍</Button><Button size="xs" variant="outline" onClick={() => play(item, 0.75)}>慢速</Button><span className="text-xs text-muted-foreground">↑ 重听 · Esc 收起</span></div>{drill.result && <div className="dictation-result"><div className={`dictation-score ${drill.result.score >= DICT_PASS ? "good" : "bad"}`}>{Math.round(drill.result.score * 100)}% <span>{dictationVerdict(drill.result.score)}</span><span className="dictation-next">{passed ? "已移出错句本" : "Enter 再练一次"}</span></div><p className="dictation-words">{drill.result.words.map((word, index) => <span key={`${word.text}-${index}`} className={`dw ${word.s}`}>{word.s !== "ok" && word.typed && word.s !== "miss" ? <s>{word.typed}</s> : null}{word.text} </span>)}{drill.result.extras.length > 0 && <small>多写了：{drill.result.extras.join("、")}</small>}</p><div className="dictation-legend"><span className="dw spell">拼写</span><span className="dw wrong">听错</span><span className="dw miss">漏听</span></div></div>}</div>}
        </article>;
      })}</div>
    </section>) : <EmptyState title="还没有错句。" detail="在播放器里点「✎ 听写」开始练习。" />}
  </div>;
}

function BadgeText({ children }: { children: React.ReactNode }) {
  return <span className="status-badge warn">{children}</span>;
}
