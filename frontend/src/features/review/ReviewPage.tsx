import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Notice, PageHeader } from "@/components/ui/page";
import { api, legacyUrl, post, routeUrl } from "@/lib/api";
import { formatMeaningHtml, speak } from "@/lib/legacy";

interface ReviewClip { src: string; start: number; end: number }
interface ReviewCard {
  en: string;
  zh?: string;
  note?: string;
  phonetic?: string;
  sentence?: string;
  sentenceZh?: string;
  spans?: [number, number][];
  type?: "word" | "phrase";
  book?: boolean;
  isNew?: boolean;
  videoId?: string;
  videoGone?: boolean;
  articleId?: string;
  articleTitle?: string;
  articleIndex?: number;
  sentenceIndex?: number;
  time?: number;
  clip?: ReviewClip;
  preview?: Record<string, string>;
}
interface ReviewState {
  cards: ReviewCard[];
  due: number;
  new: number;
  newLeft: number;
  total: number;
  learning: number;
  mature: number;
  nextDue: number | null;
  reviewedToday: number;
  reserve?: ReviewCard[];
  book?: { id: string; bookTitle: string; left: number };
  breakdown?: { due: number; newSaved: number; newBook: number; bookLeft: number | null };
}

const GRADES = [
  ["again", "忘记了", "1"],
  ["hard", "有点难", "2"],
  ["good", "记得", "3"],
  ["easy", "很简单", "4"],
] as const;

function stem(word: string) {
  const value = word.toLowerCase().replaceAll("’", "'");
  return value.endsWith("s") && value.length > 3 ? value.slice(0, -1) : value;
}

function findSpans(sentence: string, word: string): [number, number][] {
  const tokens: { text: string; index: number }[] = [];
  const matcher = /[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*/gu;
  for (const match of sentence.matchAll(matcher)) tokens.push({ text: match[0], index: match.index ?? 0 });
  const parts = word.trim().split(/\s+/);
  const out: [number, number][] = [];
  let from = 0;
  for (const part of parts) {
    const index = tokens.findIndex((token, position) => position >= from && token.text.toLowerCase().replaceAll("’", "'").startsWith(stem(part)));
    if (index < 0) return [];
    out.push([tokens[index].index, tokens[index].index + tokens[index].text.length]);
    from = index + 1;
  }
  return out;
}

function SentenceWithSpans({ sentence, spans, answer }: { sentence: string; spans: [number, number][]; answer: boolean }) {
  const pieces: React.ReactNode[] = [];
  let at = 0;
  [...spans].sort((a, b) => a[0] - b[0]).forEach(([start, end], index) => {
    if (start > at) pieces.push(sentence.slice(at, start));
    pieces.push(answer
      ? <mark className="cloze-answer" key={index}>{sentence.slice(start, end)}</mark>
      : <span className="cloze" key={index} style={{ minWidth: `${Math.max(3, end - start) * 0.62}em` }} aria-label="空白" />);
    at = end;
  });
  if (at < sentence.length) pieces.push(sentence.slice(at));
  return <>{pieces}</>;
}

export function ReviewPage() {
  const [state, setState] = useState<ReviewState | null>(null);
  const [queue, setQueue] = useState<ReviewCard[]>([]);
  const [total, setTotal] = useState(0);
  const [finished, setFinished] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [typed, setTyped] = useState("");
  const [showHint, setShowHint] = useState(false);
  const [error, setError] = useState("");
  const [flash, setFlash] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const audio = useRef<HTMLAudioElement | null>(null);
  const clipEnd = useRef<number | null>(null);
  const examplesRequested = useRef(false);
  const doneRefreshed = useRef(false);
  const card = queue[0] ?? null;

  useEffect(() => {
    let cancelled = false;
    setError("");
    doneRefreshed.current = false;
    setState(null);
    setQueue([]);
    setFinished(0);
    setTotal(0);
    api<ReviewState>("/api/review").then(data => {
      if (cancelled) return;
      setState(data);
      setQueue(data.cards || []);
      setTotal((data.cards || []).length);
    }).catch((reason: Error) => {
      if (!cancelled) setError(reason.message);
    });
    return () => { cancelled = true; };
  }, [revision]);

  useEffect(() => {
    if (!state || examplesRequested.current) return;
    const missing = [...queue, ...(state.reserve || [])].filter(item => item.book && !item.sentence).map(item => item.en);
    if (!missing.length) return;
    examplesRequested.current = true;
    post<Record<string, { sentence: string; sentenceZh?: string }>>("/api/wordbook/examples", { words: missing }).then(found => {
      setQueue(items => items.map(item => item.book && !item.sentence && found[item.en] ? { ...item, ...found[item.en], spans: [] } : item));
      setState(current => current ? { ...current, reserve: (current.reserve || []).map(item => item.book && !item.sentence && found[item.en] ? { ...item, ...found[item.en], spans: [] } : item) } : current);
    }).catch(() => {
      examplesRequested.current = false;
    });
  }, [state, queue]);

  useEffect(() => {
    setRevealed(false);
    setTyped("");
    setShowHint(false);
    setBusy(false);
  }, [card]);

  const firstMeet = Boolean(card?.book && card.isNew);
  const spans = card?.sentence ? (card.spans?.length ? card.spans : findSpans(card.sentence, card.en)) : [];
  const cloze = Boolean(card?.sentence && spans.length && !firstMeet);

  function ensureAudio() {
    if (!audio.current) {
      audio.current = new Audio();
      audio.current.addEventListener("timeupdate", () => {
        if (audio.current && clipEnd.current !== null && audio.current.currentTime >= clipEnd.current) {
          audio.current.pause();
          clipEnd.current = null;
        }
      });
    }
    return audio.current;
  }

  function playSentence(slow = false) {
    if (!card) return;
    if (card.clip) {
      const player = ensureAudio();
      if (!player.src.endsWith(card.clip.src)) player.src = card.clip.src;
      const start = () => {
        if (!card.clip) return;
        player.currentTime = card.clip.start;
        clipEnd.current = card.clip.end;
        player.playbackRate = slow ? 0.75 : 1;
        player.play().catch(() => card.sentence && void speak(card.sentence, slow ? 0.7 : 1));
      };
      if (player.readyState >= 1) start();
      else player.addEventListener("loadedmetadata", start, { once: true });
    } else if (card.sentence) {
      void speak(card.sentence, slow ? 0.7 : 1);
    }
  }

  function replay() {
    if (!card) return;
    if (revealed && card.sentence) playSentence();
    else void speak(card.en, 0.85);
  }

  async function refreshDone() {
    if (!finished) return;
    try {
      const next = await api<ReviewState>("/api/review");
      setState(current => current ? { ...current, ...next } : next);
    } catch {
      // Keep the numbers already shown when the refresh fails.
    }
  }

  useEffect(() => {
    if (state && queue.length === 0 && finished > 0 && !doneRefreshed.current) {
      doneRefreshed.current = true;
      void refreshDone();
    }
  }, [queue.length, finished, state]);

  async function markKnown(firstBookWord = false) {
    if (!card || (firstBookWord && (revealed || !firstMeet))) return;
    setBusy(true);
    try {
      await post("/api/known", { en: card.en, known: true });
      const reserve = state?.reserve || [];
      const nextQueue = queue.slice(1);
      if (card.isNew && reserve.length) {
        nextQueue.push(reserve[0]);
        setState(current => current ? { ...current, reserve: reserve.slice(1) } : current);
      } else {
        setTotal(value => Math.max(0, value - 1));
      }
      setQueue(nextQueue);
      setFlash(`已标为认识：${card.en}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  function reveal() {
    if (!card || revealed) return;
    setRevealed(true);
    void speak(card.en);
  }

  async function grade(value: string) {
    if (!card || !revealed || busy) return;
    setBusy(true);
    setError("");
    try {
      const book = card.book ? {
        book: card.book, zh: card.zh, note: card.note, phonetic: card.phonetic, sentence: card.sentence,
        sentenceZh: card.sentenceZh, spans, videoId: card.videoId, time: card.time,
        articleId: card.articleId, sentenceIndex: card.sentenceIndex,
      } : {};
      const response = await post<{ srs: unknown; dueCount: number }>("/api/review", { en: card.en, grade: value, ...book });
      const nextQueue = queue.slice(1);
      setFinished(count => count + 1);
      if (value === "again") {
        nextQueue.push({ ...card, isNew: false, spans, srs: response.srs } as ReviewCard & { srs: unknown });
        setTotal(count => count + 1);
      }
      setQueue(nextQueue);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target?.tagName === "INPUT" || target?.tagName === "TEXTAREA" || target?.isContentEditable;
      if (typing) {
        if (event.key === "Enter") reveal();
        return;
      }
      if (firstMeet && !revealed && (event.key === "k" || event.key === "K")) { event.preventDefault(); void markKnown(true); return; }
      if ((event.key === " " || event.key === "Enter") && !revealed && !firstMeet) { event.preventDefault(); reveal(); return; }
      if (event.key === "r" || event.key === "R") { event.preventDefault(); replay(); return; }
      if (revealed && ["1", "2", "3", "4"].includes(event.key)) {
        event.preventDefault();
        void grade(GRADES[Number(event.key) - 1][0]);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const left = queue.length;
  const typedCheck = revealed && typed.trim()
    ? [card?.en.toLowerCase(), cloze ? spans.map(([start, end]) => card?.sentence?.slice(start, end)).join(" ").toLowerCase().replaceAll("’", "'") : null]
      .filter(Boolean).includes(typed.trim().toLowerCase().replaceAll("’", "'"))
    : null;

  return <div className="study-page review-page" data-testid="review-page">
    <PageHeader title="今日复习" description="按遗忘规律安排：记得越牢，下次出现得越晚。每天的新词数量跟着学习计划，选了词书会自动补上新词。" actions={state && <div className="review-stats" aria-live="polite"><b>{left}</b><span>还要复习</span><b>{state.reviewedToday + finished}</b><span>今天已复习</span><b>{state.mature}</b><span>已记牢</span></div>} />
    <nav className="word-tabs" aria-label="单词"><a href={routeUrl("/review")} className="active">今日复习</a><a href={routeUrl("/wordbook")}>词书</a><a href={routeUrl("/vocab")}>单词短语</a><a href={routeUrl("/sentences")}>金句摘录</a></nav>
    {error && <Notice kind="error" retry={() => setRevision(value => value + 1)}>{error}</Notice>}
    {flash && <Notice kind="success">{flash}</Notice>}
    {state?.breakdown && <p className="review-breakdown">今日新词 <b>{state.breakdown.newSaved + state.breakdown.newBook}</b> 个{state.breakdown.bookLeft !== null ? `（词书 ${state.breakdown.newBook} · 收藏 ${state.breakdown.newSaved}）` : ""}<span>｜</span>复习旧词 <b>{state.breakdown.due}</b> 个{state.breakdown.bookLeft !== null && <><span>｜</span>词书还剩 <b>{state.breakdown.bookLeft}</b> 个</>}</p>}

    {!state && !error && <p role="status" className="text-sm text-muted-foreground">正在读取复习队列…</p>}
    {state && !card && <section className="review-done"><div className="review-done-box"><h2>{finished ? `今天复习了 ${finished} 次，完成了` : "现在没有要复习的词"}</h2><p>{state.nextDue ? `下一个词 ${new Date(Math.max(state.nextDue * 1000, Date.now())).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })} 到期。` : ""}{state.newLeft - state.new > 0 ? ` 还有 ${state.newLeft - state.new} 个新词明天继续。` : ""}</p><div className="review-done-links"><Button asChild variant="outline"><a href={routeUrl("/wordbook")}>词书</a></Button><Button asChild variant="outline"><a href={routeUrl("/vocab")}>我的生词</a></Button><Button asChild><a href={routeUrl("/listening")}>去视频精听</a></Button></div></div></section>}

    {card && <section className="review-card" aria-live="polite">
      <div className="review-top"><span className={"status-badge " + (card.isNew ? "info" : "muted")}>{firstMeet ? "词书新词" : card.isNew ? "新词" : "复习"}</span><span className="review-source">{card.videoId ? (card.videoGone ? <span className="muted">来自视频（已删除）</span> : <a href={legacyUrl(`/player/${encodeURIComponent(card.videoId)}?t=${card.time || 0}`)}>▶ 来自视频</a>) : card.articleId ? <a href={legacyUrl(`/reading/${encodeURIComponent(card.articleId)}${card.sentenceIndex != null ? `?sentence=${card.sentenceIndex}` : ""}`)}>¶ 来自文章{card.articleTitle ? `：${card.articleTitle}` : ""}</a> : card.book && state?.book ? <a href={routeUrl("/wordbook")}>▦ {state.book.bookTitle}</a> : null}</span><span className="review-progress">{finished + 1} / {total}</span></div>

      <p className="review-prompt">{firstMeet ? "认识这个词吗？" : cloze ? `空白处是哪个${card.type === "phrase" ? "短语" : "词"}？` : "这个意思用英文怎么说？"}</p>
      <div className="review-sentence">
        {firstMeet ? (!revealed ? <><span className="review-bookword">{card.en}</span>{card.phonetic && <span className="ph">/{card.phonetic}/</span>}<button type="button" className="iconbtn" title="再听一遍（R）" onClick={() => void speak(card.en)}>🔊 <kbd>R</kbd></button></> : card.sentence ? <SentenceWithSpans sentence={card.sentence} spans={spans} answer /> : <span className="muted">暂无例句</span>)
          : cloze && card.sentence ? <SentenceWithSpans sentence={card.sentence} spans={spans} answer={revealed} />
            : <div className="review-meaning-prompt" dangerouslySetInnerHTML={{ __html: formatMeaningHtml(card.zh || "（没有释义）") }} />}
      </div>

      {!firstMeet && <div className="review-controls">
        {card.sentence && <Button size="sm" variant="outline" onClick={() => playSentence()}>▶ 听例句</Button>}
        {card.sentence && <Button size="sm" variant="outline" onClick={() => playSentence(true)}>慢速</Button>}
        {cloze && card.sentenceZh && <Button size="sm" variant="ghost" onClick={() => setShowHint(value => !value)}>中文提示</Button>}
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void markKnown(false)}>✓ 认识</Button>
      </div>}
      {showHint && <p className="review-hint">{card.sentenceZh}</p>}

      {!firstMeet && <form className="review-type" onSubmit={event => { event.preventDefault(); reveal(); }}><input aria-label="写出英文" placeholder="先试着拼出来，也可以直接看答案" value={typed} disabled={revealed} onChange={event => setTyped(event.target.value)} autoFocus /><Button size="sm" type="submit" disabled={revealed}>检查</Button></form>}
      {revealed && typedCheck !== null && <p className={"review-check " + (typedCheck ? "ok" : "bad")}>{typedCheck ? "✓ 拼对了" : `✗ 你写的是 ${typed}`}</p>}

      {firstMeet && !revealed && <div className="book-actions"><Button disabled={busy} onClick={() => void markKnown(true)}>✓ 认识</Button><Button variant="outline" disabled={busy} onClick={reveal}>学这个词</Button></div>}
      {firstMeet && revealed && <div className="review-answer"><div className="review-word"><b>{card.en}</b>{card.phonetic && <span>/{card.phonetic}/</span>}<Button size="xs" variant="ghost" onClick={() => void speak(card.en)}>发音</Button></div><div className="review-meaning" dangerouslySetInnerHTML={{ __html: formatMeaningHtml(card.zh || "（没有释义）") }} /></div>}

      {!firstMeet && !revealed && <div className="review-actions"><Button onClick={reveal}>显示答案 <kbd>空格</kbd></Button></div>}
      {!firstMeet && revealed && <div className="review-answer">
        <div className="review-word"><b>{card.en}</b>{card.phonetic && <span>/{card.phonetic}/</span>}<Button size="xs" variant="ghost" onClick={() => void speak(card.en)}>发音</Button></div>
        <div className="review-meaning" dangerouslySetInnerHTML={{ __html: formatMeaningHtml(card.zh || "（没有释义）") }} />
        {card.note && <p className="review-note">{card.note}</p>}
        {card.sentence && <p className="review-sentence-zh">{card.sentenceZh}</p>}
      </div>}

      {revealed && <div className="review-grades">{GRADES.map(([value, label, key]) => <Button key={value} variant={value === "good" ? "default" : "outline"} disabled={busy} onClick={() => void grade(value)}><b>{label}</b><small>{card.preview?.[value]}</small><kbd>{key}</kbd></Button>)}</div>}
    </section>}
  </div>;
}
