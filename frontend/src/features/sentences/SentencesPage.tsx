import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Badge, EmptyState, Notice, PageHeader } from "@/components/ui/page";
import { api, legacyUrl } from "@/lib/api";
import { dictationVerdict, fmtTime, formatMeaningHtml, gradeDictation, speak } from "@/lib/legacy";
import { MarkedText } from "@/features/dictionary/MarkedText";
import { WordCard } from "@/features/dictionary/WordCard";
import { WordPopover } from "@/features/dictionary/WordPopover";
import { useDictionary } from "@/features/dictionary/useDictionary";
import { cueFor } from "@/features/dictionary/text";
import type { Cue, Note, Source as DictSource } from "@/features/dictionary/types";

interface Sentence {
  id: string; text: string; zh?: string; added?: number; videoId?: string; articleId?: string; sentenceIndex?: number; time?: number; end?: number;
  sourceTitle?: string; media?: string; videoGone?: boolean; articleGone?: boolean;
}
interface Lesson {
  source?: "local" | "api"; cached?: boolean; sentence?: string; translation?: string;
  structure: { segment: string; role: string }[];
  vocabulary: { word: string; lemma: string; pos?: string; meaning: string; tags?: string[]; phonetic?: string }[];
  expressions: { phrase: string; explanation: string }[];
}
type Source = "all" | "video" | "article";
interface PracticeState { typed: string; result?: ReturnType<typeof gradeDictation>; hint: boolean }
const firstLetterHint = (text: string) => text.replace(/[A-Za-z][A-Za-z'’-]*/g, word => word[0] + "_".repeat(Math.max(1, word.length - 1)));

function sourceLabel(item: Sentence) {
  const title = (item.sourceTitle || "").trim();
  const wrapped = title ? (title.startsWith("《") ? title : `《${title}》`) : "";
  if (item.videoId && !item.videoGone) return <span>视频 · <a href={legacyUrl(`/player/${encodeURIComponent(item.videoId)}?t=${item.time || 0}`)}>{wrapped || "原视频"}{Number.isFinite(Number(item.time)) ? ` ${fmtTime(Number(item.time))}` : ""} ↗</a></span>;
  if (item.articleId && !item.articleGone) return <span>文章 · <a href={legacyUrl(`/reading/${encodeURIComponent(item.articleId)}#s${item.sentenceIndex || 0}`)}>{wrapped || "原文章"} ↗</a></span>;
  if (item.videoId) return <span>视频（已删除）</span>;
  if (item.articleId) return <span>文章（已删除）</span>;
  return <span>{wrapped}</span>;
}
function sourceText(item: Sentence) {
  const title = (item.sourceTitle || "").trim();
  const wrapped = title ? (title.startsWith("《") ? title : `《${title}》`) : "";
  if (item.videoId) {
    if (item.videoGone) return "视频（已删除）";
    return `视频 · ${wrapped || "原视频"}${Number.isFinite(Number(item.time)) ? ` ${fmtTime(Number(item.time))}` : ""}`;
  }
  if (item.articleId) return item.articleGone ? "文章（已删除）" : `文章 · ${wrapped || "原文章"}`;
  return wrapped;
}

function dictSource(item: Sentence): DictSource {
  if (item.videoId) return { videoId: item.videoId, time: item.time || 0 };
  if (item.articleId) return { articleId: item.articleId, sentenceIndex: item.sentenceIndex || 0 };
  return {};
}

interface WordPopState {
  anchor: HTMLElement;
  note: Note;
  cue: Cue;
  source: DictSource;
  wordIndex?: number;
  inline: boolean;
}

function lessonCue(item: Sentence | null, lesson: Lesson | null): Cue {
  const cue = cueFor(item?.text || "", item?.zh || "", item?.sentenceIndex || 0);
  cue.notes = {};
  for (const word of lesson?.vocabulary || []) {
    cue.notes[`w:${word.word}`] = {
      type: "word", en: word.word, zh: word.meaning, pos: word.pos, phonetic: word.phonetic,
      tags: word.tags || [], lemma: word.lemma || word.word, lookup: true,
    };
  }
  for (const phrase of lesson?.expressions || []) {
    cue.notes[`p:${phrase.phrase}`] = { type: "phrase", en: phrase.phrase, zh: phrase.explanation };
  }
  return cue;
}

export function SentencesPage() {
  const [items, setItems] = useState<Sentence[]>([]);
  const [source, setSource] = useState<Source>("all");
  const [query, setQuery] = useState("");
  const [practice, setPractice] = useState(false);
  const [practiceState, setPracticeState] = useState<Record<string, PracticeState>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [remove, setRemove] = useState<Sentence | null>(null);
  const [lessonItem, setLessonItem] = useState<Sentence | null>(null);
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [lessonLoading, setLessonLoading] = useState(false);
  const [lessonError, setLessonError] = useState("");
  const [lessonEngine, setLessonEngine] = useState(() => {
    try { const saved = localStorage.getItem("lessonEngine"); return saved === "local" || saved === "api" ? saved : "auto"; } catch { return "auto"; }
  });
  const dictionary = useDictionary();
  const [pop, setPop] = useState<WordPopState | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const clipEnd = useRef<number | null>(null);
  const lessonCache = useRef(new Map<string, Lesson>());

  const load = async () => {
    setLoading(true); setError("");
    try { setItems(await api<Sentence[]>("/api/sentences")); }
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
  useEffect(() => {
    const clear = () => lessonCache.current.clear();
    window.addEventListener("profilechange", clear);
    return () => window.removeEventListener("profilechange", clear);
  }, []);
  const show = useMemo(() => items.filter(item => {
    const typedSource = item.videoId ? "video" : item.articleId ? "article" : "all";
    const text = `${item.text} ${item.zh || ""} ${item.sourceTitle || ""}`.toLowerCase();
    return (source === "all" || typedSource === source) && (!query.trim() || text.includes(query.trim().toLowerCase()));
  }), [items, source, query]);
  const playClip = (item: Sentence) => {
    if (!item.media || !audio.current) { void speak(item.text, 0.95); return; }
    const element = audio.current;
    const start = () => { element.currentTime = item.time || 0; clipEnd.current = item.end ?? null; void element.play().catch(() => undefined); };
    const media = legacyUrl(item.media);
    if (!element.src.endsWith(item.media)) { element.src = media; element.addEventListener("loadedmetadata", start, { once: true }); element.load(); }
    else start();
  };
  const copy = async (item: Sentence) => {
    const text = item.zh ? `${item.text}\n${item.zh}` : item.text;
    try { await navigator.clipboard.writeText(text); setNotice("已复制句子。"); }
    catch {
      const area = document.createElement("textarea");
      area.value = text; area.style.position = "fixed"; area.style.opacity = "0";
      document.body.appendChild(area); area.select();
      const copied = document.execCommand("copy");
      area.remove();
      if (copied) setNotice("已复制句子。"); else setError("浏览器不允许写入剪贴板。");
    }
  };
  const removeItem = async () => {
    if (!remove) return;
    setBusy(true);
    try {
      await api(`/api/sentences/${encodeURIComponent(remove.id)}`, { method: "DELETE" });
      setRemove(null); setNotice("已删除收藏句子。"); await load();
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const check = (item: Sentence) => {
    const typed = practiceState[item.id]?.typed.trim() || "";
    if (!typed) { setError("先输入你的英文回译。"); return; }
    setPracticeState(state => ({ ...state, [item.id]: { ...state[item.id], typed, result: gradeDictation(item.text, typed) } }));
    setError("");
  };
  const openLookup = async (anchor: HTMLElement, word: string, item: Sentence, wordIndex?: number) => {
    setPop(null);
    try {
      const note = await dictionary.lookup(word);
      setPop({ anchor, note, cue: cueFor(item.text, item.zh, item.sentenceIndex || 0), source: dictSource(item), wordIndex, inline: false });
    } catch (reason) {
      setNotice(String((reason as Error).message || reason));
    }
  };
  const openLessonWord = (anchor: HTMLElement, note: Note) => {
    if (!lessonItem) return;
    setPop({ anchor, note, cue: lessonCue(lessonItem, lesson), source: dictSource(lessonItem), inline: true });
  };
  const toggleExpression = async (phrase: string, explanation: string) => {
    if (!lessonItem) return;
    const note: Note = { type: "phrase", en: phrase, zh: explanation };
    try {
      const next = await dictionary.toggleSaved(note, lessonCue(lessonItem, lesson), dictSource(lessonItem));
      if (next !== null) setNotice(next ? "已收藏" : "已取消收藏");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
  };
  const openLesson = async (item: Sentence, force = false, engine = lessonEngine) => {
    setPop(null); setLessonItem(item); setLessonError("");
    const cacheKey = `${item.id}:${engine}:${localStorage.getItem("track") || ""}:${item.text}`;
    const memory = lessonCache.current.get(cacheKey);
    if (memory && !force) { setLesson({ ...memory, cached: true }); setLessonLoading(false); return; }
    setLesson(null); setLessonLoading(true);
    try {
      const body: Record<string, unknown> = { sentenceId: item.id };
      if (engine !== "auto") body.engine = engine;
      if (force) body.force = true;
      const result = await api<Lesson>("/api/sentence/analyze", { method: "POST", body: JSON.stringify(body) });
      lessonCache.current.set(cacheKey, result);
      lessonCache.current.set(`${item.id}:${result.source === "api" ? "api" : "local"}:${localStorage.getItem("track") || ""}:${item.text}`, result);
      setLesson(result);
    } catch (reason) { setLessonError(String((reason as Error).message || reason)); }
    finally { setLessonLoading(false); }
  };
  const sourceCounts = { all: items.length, video: items.filter(item => item.videoId).length, article: items.filter(item => item.articleId).length };
  const exportMarkdown = () => {
    const lines = ["# 金句摘录", ""];
    for (const item of show) {
      lines.push(`- **${item.text}**`);
      if (item.zh) lines.push(`  ${item.zh}`);
      lines.push(`  *来源：${sourceText(item)}*`, "");
    }
    const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "金句摘录.md";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };

  return <div className="page-stack" data-testid="sentences-page">
    <PageHeader title="收藏句子" description="想背下来、写作和口语里能用的整句。可以从原文或译文直接回译练习。" actions={<div className="flex gap-2"><Button size="sm" variant="outline" onClick={exportMarkdown}>导出 Markdown</Button><Button size="sm" variant={practice ? "default" : "outline"} aria-pressed={practice} onClick={() => setPractice(value => !value)}>{practice ? "退出练习" : "练习模式"}</Button></div>} />
    {error && <Notice kind="error">{error}</Notice>}
    {notice && <Notice kind="success">{notice}</Notice>}
    <div className="filter-bar"><div className="segmented-tabs compact" role="tablist" aria-label="句子来源">{([["all", "全部"], ["video", "视频"], ["article", "文章"]] as [Source, string][]).map(([value, label]) => <button key={value} role="tab" type="button" aria-selected={source === value} className={source === value ? "active" : ""} onClick={() => setSource(value)}>{label}<span>{sourceCounts[value]}</span></button>)}</div><input className="inline-search" value={query} onChange={event => setQuery(event.target.value)} placeholder="搜索句子、译文或来源" aria-label="搜索收藏句子" /><span className="text-sm text-muted-foreground">{show.length === items.length ? `${items.length} 句` : `${show.length} / ${items.length} 句`}</span></div>
    {loading ? <p role="status" className="text-sm text-muted-foreground">正在读取收藏句子…</p> : show.length ? <div className="sentence-list">{show.map(item => {
      const state = practiceState[item.id] || { typed: "", hint: false };
      return <article className="sentence-card" key={item.id}>
        {practice ? <div className="practice-box">
          <p className="practice-prompt">根据中文回译英文</p>
          {item.zh ? <p className="practice-zh">{item.zh}</p> : <p className="practice-zh">（该句暂无中文译文，可点击朗读听原声）</p>}
          <textarea rows={3} value={state.typed} onChange={event => setPracticeState(values => ({ ...values, [item.id]: { ...state, typed: event.target.value } }))} onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); check(item); } }} placeholder="根据中文意思输入英文，按 Enter 提交" aria-label="英文回译" />
          {state.result && <div className="dictation-result"><div className={`dictation-score ${Math.round(state.result.score * 100) >= 85 ? "good" : Math.round(state.result.score * 100) >= 60 ? "" : "bad"}`}>得分 {Math.round(state.result.score * 100)}% <span>{dictationVerdict(state.result.score)}</span></div><p className="dictation-words">{state.result.words.map((word, index) => <span key={`${word.text}-${index}`} className={`dw ${word.s}`} title={word.typed ? `你写的是：${word.typed}` : undefined}>{word.s !== "ok" && word.typed && word.s !== "miss" ? <s>{word.typed}</s> : null}{word.text} </span>)}{state.result.extras.length > 0 && <small>多写了：{state.result.extras.join("、")}</small>}</p><div className="dictation-legend"><span className="dw spell">拼写</span><span className="dw wrong">听错</span><span className="dw miss">漏听</span></div><p className="practice-source">{item.text}</p></div>}
          <div className="flex gap-2"><Button size="sm" onClick={() => check(item)}>核对</Button><Button size="sm" variant="outline" onClick={() => void playClip(item)}>{item.media ? "播放原声" : "朗读"}</Button><Button size="sm" variant="outline" onClick={() => setPracticeState(values => ({ ...values, [item.id]: { ...state, hint: !state.hint } }))}>{state.hint ? "隐藏提示" : "显示提示（首字母）"}</Button>{state.hint && <Button size="sm" variant="outline" onClick={() => void speak(item.text)}>听原句</Button>}</div>
          {state.hint && <p className="practice-source">{firstLetterHint(item.text)}</p>}
          <p className="source-tags">{sourceLabel(item)}</p>
        </div> : <>
          <div className="sentence-body"><MarkedText className="sentence-en marked-text" text={item.text} learning={dictionary.saved} onWord={(word, index, event) => void openLookup(event.currentTarget, word, item, index)} />{item.zh && <p className="sentence-zh">{item.zh}</p>}<p className="source-tags">{sourceLabel(item)}</p></div>
          <div className="sentence-actions">{item.media && <Button size="xs" variant="outline" onClick={() => playClip(item)}>原声</Button>}<Button size="xs" variant="outline" onClick={() => void speak(item.text)}>朗读</Button>{item.videoId && !item.videoGone && <Button size="xs" variant="outline" onClick={() => window.location.assign(legacyUrl(`/player/${encodeURIComponent(item.videoId!)}?t=${item.time || 0}`))}>跳转视频</Button>}{item.articleId && !item.articleGone && <Button size="xs" variant="outline" onClick={() => window.location.assign(legacyUrl(`/reading/${encodeURIComponent(item.articleId!)}#s${item.sentenceIndex || 0}`))}>跳转原文</Button>}<Button size="xs" variant="outline" onClick={() => void copy(item)}>复制</Button><Button size="xs" variant="outline" onClick={() => void openLesson(item)}>解析</Button><Button size="xs" variant="ghost" onClick={() => setRemove(item)}>删除</Button></div>
        </>}
      </article>;
    })}</div> : query ? <EmptyState title="没有找到符合当前筛选或搜索条件的金句。" /> : <EmptyState title="还没有金句摘录。" detail="在播放器右侧的逐句原文里，或文章里每句后面，点星标即可收入「金句摘录」。" />}
    <ConfirmDialog open={!!remove} title="删除这条收藏句子？" description="只会从收藏中移除，不影响原视频或文章。" confirmLabel="删除" danger busy={busy} onConfirm={removeItem} onOpenChange={open => !open && setRemove(null)} />
    <Dialog open={!!lessonItem} onOpenChange={open => !open && (pop ? setPop(null) : setLessonItem(null))}><DialogContent
      className="wide-dialog lesson-dialog"
      onEscapeKeyDown={event => {
        if (!pop) return;
        event.preventDefault();
        setPop(null);
      }}
      onPointerDownOutside={event => {
        if (!pop) return;
        const target = event.target as Node;
        if ((target as Element)?.closest?.("[data-testid=word-popover]")) event.preventDefault();
      }}
    >
      <DialogTitle>单句精讲</DialogTitle>
      <DialogDescription>{lessonItem?.text}</DialogDescription>
      <div className="lesson-toolbar"><Button size="xs" variant="outline" onClick={() => lessonItem && playClip(lessonItem)}>播放原句</Button><label>解析引擎<select value={lessonEngine} onChange={event => {
        const value = event.target.value;
        setLessonEngine(value);
        try { if (value === "auto") localStorage.removeItem("lessonEngine"); else localStorage.setItem("lessonEngine", value); } catch { /* ignore */ }
        if (lessonItem) void openLesson(lessonItem, false, value);
      }}><option value="auto">跟随设置</option><option value="local">本地解析</option><option value="api">AI 精讲</option></select></label><Button size="xs" variant="outline" disabled={lessonLoading} onClick={() => lessonItem && void openLesson(lessonItem, true)}>重新解析</Button></div>
      {lessonLoading ? <p role="status">正在生成精讲…</p> : lessonError ? <Notice kind="error" retry={() => lessonItem && void openLesson(lessonItem)}>{lessonError}</Notice> : lesson ? <div className="lesson-content">
        <section><h3>句子结构</h3><div className="lesson-structure">{lesson.structure.map((part, index) => <div key={index}><b>{part.segment}</b><span>{part.role}</span></div>)}</div></section>
        <section><h3>重点词汇</h3>{lesson.vocabulary.length ? <div className="lesson-cards">{lesson.vocabulary.map((word, index) => {
          const note = lessonCue(lessonItem, lesson).notes?.[`w:${word.word}`];
          return <div className="lesson-card" key={`${word.lemma}-${index}`}><div><button type="button" className="word-link" title="查看释义与收藏" onClick={event => note && openLessonWord(event.currentTarget, note)}>{word.word}</button>{word.phonetic && <span className="phonetic">/{word.phonetic}/</span>}{word.pos && <Badge>{word.pos}</Badge>}</div><p>{word.meaning}</p>{!!word.tags?.length && <small>{word.tags.join(" · ")}</small>}</div>;
        })}</div> : <p className="text-sm text-muted-foreground">这句没有额外的重点词。</p>}</section>
        <section><h3>重点搭配</h3>{lesson.expressions.length ? <div className="lesson-cards">{lesson.expressions.map((expression, index) => {
          const saved = dictionary.saved.has(expression.phrase.toLowerCase());
          return <div className="lesson-card" key={index}><div><strong>{expression.phrase}</strong><button type="button" className={`lesson-save${saved ? " is-saved" : ""}`} title={saved ? "取消收藏短语" : "收藏短语"} aria-label={saved ? "取消收藏短语" : "收藏短语"} aria-pressed={saved} onClick={() => void toggleExpression(expression.phrase, expression.explanation)}><svg viewBox="0 0 24 24" aria-hidden="true" fill={saved ? "currentColor" : "none"} stroke="currentColor" strokeWidth={saved ? 0 : 1.8} strokeLinejoin="round"><path d="M12 3.7l2.6 5.3 5.8.85-4.2 4.1 1 5.75L12 17l-5.2 2.7 1-5.75-4.2-4.1 5.8-.85z" /></svg></button></div><p dangerouslySetInnerHTML={{ __html: formatMeaningHtml(expression.explanation) }} /></div>;
        })}</div> : <p className="text-sm text-muted-foreground">这句没有固定搭配。</p>}</section>
        {lesson.source && <p className="text-xs text-muted-foreground">来源：{lesson.source === "api" ? "API 模型" : "本地规则"}{lesson.cached ? " · 已缓存" : ""}</p>}
      </div> : null}
      {pop?.inline && <WordPopover anchor={pop.anchor} inline onClose={() => setPop(null)}><WordCard note={pop.note} cue={pop.cue} source={pop.source} dictionary={dictionary} onClose={() => setPop(null)} onNotice={setNotice} /></WordPopover>}
      <DialogFooter><DialogClose asChild><Button variant="outline" size="sm">关闭</Button></DialogClose></DialogFooter>
    </DialogContent></Dialog>
    {pop && !pop.inline && <WordPopover anchor={pop.anchor} onClose={() => setPop(null)}><WordCard note={pop.note} cue={pop.cue} source={pop.source} wordIndex={pop.wordIndex} dictionary={dictionary} onClose={() => setPop(null)} onNotice={setNotice} /></WordPopover>}
  </div>;
}
