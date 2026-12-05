import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { Badge, EmptyState, Notice, PageHeader } from "@/components/ui/page";
import { api, legacyUrl, routeUrl } from "@/lib/api";
import { downloadCsv, formatMeaningHtml, speak } from "@/lib/legacy";

interface Srs { due: number; ivl: number; reps?: number }
interface VocabItem {
  key?: string; type?: "word" | "phrase"; en: string; zh?: string; phonetic?: string; note?: string; status: "unseen" | "learning" | "known";
  srs?: Srs; sources?: string[]; sentence?: string; sentenceZh?: string; sentenceIndex?: number; time?: number;
  videoId?: string; videoGone?: boolean; articleId?: string; articleGone?: boolean; sourceTitle?: string; sourceKind?: string;
  clip?: { src: string; start: number; end: number };
}
const sourceLabels: Record<string, string> = { video: "视频", article: "文章", saved: "收藏", marked: "标记认识", core: "高频核心词", cet4: "四级", cet6: "六级", ky: "考研", ielts: "雅思", toefl: "托福" };
const statusLabels = { unseen: "未开始", learning: "学习中", known: "已掌握" };

function srsLabel(item: VocabItem) {
  if (item.status !== "learning") return "";
  if (!item.srs) return "新词";
  if (item.srs.due * 1000 <= Date.now()) return "待复习";
  const midnight = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const days = Math.round((midnight(new Date(item.srs.due * 1000)) - midnight(new Date())) / 86400000);
  return `${item.srs.ivl >= 21 ? "已记牢 · " : ""}${days === 0 ? "今天稍后" : days === 1 ? "明天" : `${days} 天后`}复习`;
}
function titleWithMarks(value?: string) {
  const text = String(value || "").trim();
  if (!text) return "";
  return text.startsWith("《") ? text : `《${text}》`;
}

export function VocabularyPage() {
  const [items, setItems] = useState<VocabItem[]>([]);
  const [status, setStatus] = useState<"all" | "learning" | "known">("all");
  const [source, setSource] = useState("all");
  const [article, setArticle] = useState(() => new URLSearchParams(location.hash.split("?")[1] || "").get("article") || "");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [remove, setRemove] = useState<VocabItem | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const clipEnd = useRef<number | null>(null);

  const load = async () => {
    setLoading(true); setError("");
    try { setItems(await api<VocabItem[]>("/api/vocab")); }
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
  const playClip = (clip?: VocabItem["clip"]) => {
    const element = audio.current;
    if (!clip || !element) return;
    const start = () => { element.currentTime = clip.start; clipEnd.current = clip.end; void element.play().catch(() => undefined); };
    const url = legacyUrl(clip.src);
    if (!element.src.endsWith(clip.src)) { element.src = url; element.addEventListener("loadedmetadata", start, { once: true }); element.load(); }
    else start();
  };
  const setKnown = async (item: VocabItem, known: boolean) => {
    setBusy(true); setError("");
    try {
      await api("/api/known", { method: "POST", body: JSON.stringify({ en: item.en, known }) });
      await load(); setNotice(known ? `已标记 ${item.en} 为认识。` : `已重新开始复习 ${item.en}。`);
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const removeItem = async () => {
    if (!remove) return;
    setBusy(true);
    try {
      await api(`/api/vocab/${encodeURIComponent(remove.en.toLowerCase())}`, { method: "DELETE" });
      setRemove(null); setNotice(`已删除「${remove.en}」。`); await load();
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const usedSources = [...new Set(items.flatMap(item => item.sources || []))];
  const effectiveSource = source === "all" || usedSources.includes(source) ? source : "all";
  const shown = items.filter(item => (!article || item.articleId === article) && (status === "all" || item.status === status) && (effectiveSource === "all" || (item.sources || []).includes(effectiveSource)));
  const sourceText = (item: VocabItem) => {
    const liveArticle = !!item.articleId && !item.articleGone;
    const liveVideo = !!item.videoId && !item.videoGone;
    if (liveArticle && (item.sourceKind === "article" || !liveVideo)) return <span>文章 · <a href={routeUrl(`/reading/${encodeURIComponent(item.articleId!)}#s${item.sentenceIndex || 0}`)}>{titleWithMarks(item.sourceTitle) || "原文章"} ↗</a></span>;
    if (liveVideo) return <span>视频 · <a href={legacyUrl(`/player/${encodeURIComponent(item.videoId!)}?t=${item.time || 0}`)}>{titleWithMarks(item.sourceTitle) || "原视频"} ↗</a></span>;
    if (item.articleId && item.articleGone) return <span>文章（已删除）</span>;
    if (item.videoId && item.videoGone) return <span>视频（已删除）</span>;
    return null;
  };
  return <div className="page-stack" data-testid="vocabulary-page">
    <PageHeader title="生词本" description="你收藏、在词书里学过和标为「认识」的所有词，每个词只有一条记录。" actions={<Button size="sm" variant="outline" onClick={() => downloadCsv("我的生词.csv", [["英文", "音标", "中文", "说明", "例句", "例句翻译"], ...shown.map(item => [item.en, item.phonetic, item.zh, item.note, item.sentence, item.sentenceZh])])}>导出 CSV</Button>} />
    {error && <Notice kind="error" retry={load}>{error}</Notice>}
    {notice && <Notice kind="success">{notice}</Notice>}
    <div className="filter-bar"><div className="segmented-tabs compact" role="tablist" aria-label="学习状态">{[["all", "全部"], ["learning", "学习中"], ["known", "已掌握"]].map(([value, label]) => <button key={value} role="tab" type="button" aria-selected={status === value} className={status === value ? "active" : ""} onClick={() => setStatus(value as typeof status)}>{label}</button>)}</div><select value={effectiveSource} onChange={event => setSource(event.target.value)} aria-label="来源">{<option value="all">全部来源</option>}{usedSources.map(value => <option key={value} value={value}>{sourceLabels[value] || value}</option>)}</select><span className="text-sm text-muted-foreground">{shown.length} 个</span></div>
    {article && <div className="article-filter-note"><span>正在查看本篇生词</span><a href={routeUrl(`/reading/${encodeURIComponent(article)}`)}>返回文章</a><button type="button" onClick={() => { setArticle(""); const next = location.hash.replace(/[?&]article=[^&]+/, ""); history.replaceState(null, "", next); }}>查看全部生词</button></div>}
    {loading ? <p role="status" className="text-sm text-muted-foreground">正在读生词本…</p> : shown.length ? <div className="word-list vocabulary-list">{shown.map(item => <article className="word-list-item vocab-item" key={item.key || `${item.type}-${item.en}`}>
      <div className="vocab-main"><div className="word-head"><strong>{item.en}</strong>{item.phonetic && <span className="phonetic">/{item.phonetic}/</span>}{item.type === "phrase" && <Badge tone="info">短语</Badge>}<Badge tone={item.status === "known" ? "good" : item.status === "learning" ? "warn" : "neutral"}>{statusLabels[item.status]}</Badge><small>{srsLabel(item)}</small></div>{item.zh && <div className="word-meaning" dangerouslySetInnerHTML={{ __html: formatMeaningHtml(item.zh) }} />}{item.note && <p className="text-sm text-muted-foreground">{item.note}</p>}<div className="source-tags">来源：{sourceText(item)}<span>{(item.sources || []).filter(value => !(value === "video" && item.videoId) && !(value === "article" && item.articleId)).map(value => sourceLabels[value] || value).join(" · ")}</span></div>{item.sentence && <blockquote><p>{item.sentence}</p>{item.sentenceZh && <p>{item.sentenceZh}</p>}</blockquote>}</div>
      <div className="vocab-actions"><Button size="xs" variant="outline" onClick={() => void speak(item.en)}>发音</Button>{item.clip && <Button size="xs" variant="outline" onClick={() => playClip(item.clip)}>原声</Button>}{item.videoId && !item.videoGone && <Button asChild size="xs" variant="outline"><a href={legacyUrl(`/player/${encodeURIComponent(item.videoId)}?t=${item.time || 0}`)}>原句</a></Button>}{item.articleId && !item.articleGone && <Button asChild size="xs" variant="outline"><a href={routeUrl(`/reading/${encodeURIComponent(item.articleId)}#s${item.sentenceIndex || 0}`)}>原文</a></Button>}<Button size="xs" variant="ghost" disabled={busy} onClick={() => void setKnown(item, item.status !== "known")}>{item.status === "known" ? "取消认识" : "认识"}</Button><Button size="xs" variant="ghost" onClick={() => setRemove(item)}>删除</Button></div>
    </article>)}</div> : <EmptyState title={article ? "本篇暂无符合条件的生词" : "这里暂时没有词"} detail={article ? "换个状态或来源筛选试试。" : "在视频、文章里收藏单词，或选一本词书。"} />}
    <ConfirmDialog open={!!remove} title={`删除「${remove?.en || ""}」吗？`} description="它的复习进度会一起删除。已经标为认识的词仍然算认识。" confirmLabel="删除" danger busy={busy} onConfirm={removeItem} onOpenChange={open => !open && setRemove(null)} />
  </div>;
}
