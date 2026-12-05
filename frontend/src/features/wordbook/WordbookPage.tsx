import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Notice, PageHeader, Progress } from "@/components/ui/page";
import { api, routeUrl } from "@/lib/api";
import { formatMeaningHtml, speak } from "@/lib/legacy";

interface BookProgress { id: string; bookTitle: string; bookDesc: string; bookLevel: string; total: number; learning: number; mature: number; known: number; easy: number; left: number }
interface Upcoming { en: string; phonetic?: string; zh?: string }
interface WordbookData { books: BookProgress[]; state: { book: string | null }; easyLimit: number; perDay: number; upcoming: Upcoming[] }

export function WordbookPage() {
  const [data, setData] = useState<WordbookData>();
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = () => {
    setLoading(true);
    api<WordbookData>("/api/wordbook").then(setData).catch(reason => setError(String(reason.message || reason))).finally(() => setLoading(false));
  };
  useEffect(load, []);
  const save = async (book: string | null) => {
    if (busy) return;
    setBusy(true); setError("");
    try {
      setData(await api<WordbookData>("/api/wordbook", { method: "POST", body: JSON.stringify({ book }) }));
      setNotice(book ? "已切换词书。" : "已取消词书，仍可学习已收藏的生词。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const markKnown = async (word: string) => {
    setBusy(true); setError("");
    try {
      await api("/api/known", { method: "POST", body: JSON.stringify({ en: word, known: true }) });
      setData(await api<WordbookData>("/api/wordbook"));
      setNotice(`已标记 ${word} 为认识。`);
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const selected = data?.state.book;
  const current = data?.books.find(book => book.id === selected);
  return <div className="page-stack" data-testid="wordbook-page">
    <PageHeader title="词书" description="选一本词书，每天按学习计划自动安排新词。认识的点一下跳过，不认识的进入复习。" actions={current ? <Button asChild size="sm"><a href={routeUrl("/review")}>开始今天的新词</a></Button> : undefined} />
    {error && <Notice kind="error" retry={load}>{error}</Notice>}
    {notice && <Notice kind="success">{notice}</Notice>}
    {loading && !data ? <p role="status" className="text-sm text-muted-foreground">正在读取词书…</p> : data ? <>
      <section className="book-plan-strip"><span>每天 <b>{data.perDay}</b> 个新词 · <a href={routeUrl("/goals")}>调整计划</a></span><span>{data.easyLimit ? `自动跳过最常用的前 ${data.easyLimit} 个词（按你的词汇量）和已经认识、在学的词` : "自动跳过已经认识、正在学的词；做一次水平测试后，还会跳过比你水平简单的词"}</span>{selected && <Button size="xs" variant="ghost" disabled={busy} onClick={() => void save(null)}>不用词书</Button>}</section>
      <div className="wordbook-grid" role="radiogroup" aria-label="选择词书">{data.books.map(book => {
        const active = selected === book.id;
        const done = book.learning + book.known;
        return <button key={book.id} type="button" role="radio" aria-checked={active} className={`wordbook-card${active ? " active" : ""}`} disabled={busy} onClick={() => { if (!active) void save(book.id); }}>
          <span className="wordbook-card-head"><strong>{book.bookTitle}</strong>{active && <Badge tone="info">正在学</Badge>}</span>
          <span className="text-xs text-muted-foreground">{book.bookLevel}</span>
          <p>{book.bookDesc}</p>
          <Progress value={book.total ? done / book.total * 100 : 0} label={`${book.bookTitle}学习进度`} />
          <small>{book.total} 词 · 在学 {book.learning} · 认识 {book.known}{book.easy ? ` · 跳过 ${book.easy}` : ""} · 剩 {book.left}</small>
        </button>;
      })}</div>
      {data.upcoming.length > 0 && <section><div className="section-heading"><h2>接下来要学的词</h2><span className="text-xs text-muted-foreground">已经会的点「认识」，以后不再出现</span></div>
        <div className="word-list">{data.upcoming.map(word => <div className="word-list-item" key={word.en}><div><div className="word-head"><strong>{word.en}</strong>{word.phonetic && <span className="phonetic">/{word.phonetic}/</span>}</div><div className="word-meaning" dangerouslySetInnerHTML={{ __html: formatMeaningHtml(word.zh) }} /></div><div className="flex gap-1"><Button size="xs" variant="outline" aria-label={`朗读 ${word.en}`} onClick={() => void speak(word.en)}>发音</Button><Button size="xs" disabled={busy} onClick={() => void markKnown(word.en)}>认识</Button></div></div>)}</div>
      </section>}
    </> : null}
  </div>;
}
