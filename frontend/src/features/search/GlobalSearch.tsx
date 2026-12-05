import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { api, legacyUrl } from "@/lib/api";

type Scope = "all" | "vocab" | "sentence" | "video" | "article";
type SearchResult = { type: Exclude<Scope, "all">; title: string; subtitle?: string; status?: string; text?: string; zh?: string; context?: string; href: string };
type SearchData = { total: number; counts: Partial<Record<Exclude<Scope, "all">, number>>; results: SearchResult[] };

const scopes: [Scope, string][] = [["all", "全部"], ["vocab", "生词"], ["sentence", "收藏句子"], ["video", "视频"], ["article", "文章"]];
const resultType: Record<SearchResult["type"], string> = { vocab: "生词", sentence: "收藏句子", video: "视频", article: "文章" };
const statusLabel: Record<string, string> = { learning: "学习中", known: "已掌握", unseen: "未开始" };
const HISTORY_KEY = "searchHistory";

function readHistory() {
  try {
    const value = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && !!item.trim()).slice(0, 5) : [];
  } catch { return []; }
}

function safeHref(path: string) {
  return path.startsWith("/") && !path.startsWith("//") && !path.includes("\\") ? legacyUrl(path) : null;
}

function Highlight({ text, query }: { text: string; query: string }) {
  const parts = query.trim().split(/\s+/).filter(Boolean).sort((a, b) => b.length - a.length);
  if (!text || !parts.length) return <>{text}</>;
  const pattern = parts.map(part => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  const nodes: ReactNode[] = [];
  let start = 0;
  for (const match of text.matchAll(new RegExp(pattern, "giu"))) {
    nodes.push(text.slice(start, match.index));
    nodes.push(<mark key={match.index}>{match[0]}</mark>);
    start = match.index + match[0].length;
  }
  nodes.push(text.slice(start));
  return <>{nodes}</>;
}

export function GlobalSearch() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<Scope>("all");
  const [data, setData] = useState<SearchData | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [history, setHistory] = useState<string[]>(readHistory);
  const [active, setActive] = useState(-1);
  const input = useRef<HTMLInputElement>(null);
  const request = useRef(0);
  const restoreFocus = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setScope("all");
    setData(null);
    setError("");
    setActive(-1);
    setHistory(readHistory());
    const timer = window.setTimeout(() => input.current?.focus(), 30);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    const text = query.trim();
    if (!text) { setData(null); setPending(false); setError(""); return; }
    const controller = new AbortController();
    const id = ++request.current;
    const timer = window.setTimeout(() => {
      setPending(true);
      setError("");
      const params = new URLSearchParams({ q: text, scope, limit: "30" });
      api<SearchData>(`/api/search?${params}`, { signal: controller.signal }).then(response => {
        if (id === request.current) {
          setData({ ...response, results: (response.results || []).filter(item => item && typeof item.href === "string" && safeHref(item.href)) });
          setActive(-1);
        }
      }).catch(reason => {
        if ((reason as Error).name !== "AbortError" && id === request.current) setError(String((reason as Error).message || reason));
      }).finally(() => { if (id === request.current) setPending(false); });
    }, 180);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query, scope, attempt]);

  const results = data?.results ?? [];
  const totalCount = scopes.slice(1).reduce((sum, [name]) => sum + (Number(data?.counts?.[name as Exclude<Scope, "all">]) || 0), 0);
  const commit = (item: string) => {
    const text = item.trim();
    if (!text) return;
    const next = [text, ...history.filter(value => value.toLowerCase() !== text.toLowerCase())].slice(0, 5);
    setHistory(next);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(next));
  };
  const closeWithHistory = () => {
    commit(query);
    setOpen(false);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!results.length) return;
      event.preventDefault();
      setActive(value => event.key === "ArrowDown" ? Math.min(results.length - 1, value + 1) : Math.max(0, value < 0 ? results.length - 1 : value - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (results.length) document.getElementById(`modern-search-result-${active < 0 ? 0 : active}`)?.click();
    }
  };

  return <Dialog open={open} onOpenChange={next => { if (next) restoreFocus.current = document.activeElement as HTMLElement; setOpen(next); }}>
    <DialogTrigger asChild><Button variant="outline" size="sm" className="modern-search-trigger">搜索 <kbd>⌘K</kbd></Button></DialogTrigger>
    <DialogContent className="modern-search-dialog" aria-describedby="search-description" onCloseAutoFocus={event => { event.preventDefault(); restoreFocus.current?.focus(); }}>
      <DialogTitle>全局搜索</DialogTitle>
      <DialogDescription id="search-description">搜索生词、收藏句子、视频字幕和文章，按 Enter 打开第一条结果。</DialogDescription>
      <div className="modern-search-head">
        <input ref={input} autoFocus value={query} onChange={event => setQuery(event.target.value)} onKeyDown={onKeyDown} placeholder="搜索单词、句子、视频和文章" aria-label="搜索内容" role="combobox" aria-autocomplete="list" aria-controls="modern-search-results" aria-expanded={results.length > 0} aria-activedescendant={active >= 0 && results[active] ? `modern-search-result-${active}` : undefined} autoComplete="off" />
      </div>
      <div className="modern-search-filters" role="group" aria-label="搜索范围">
        {scopes.map(([value, label]) => <button key={value} type="button" aria-pressed={scope === value} onClick={() => setScope(value)}>
          {label}{data && <span>{(value === "all" ? totalCount : Number(data.counts?.[value as Exclude<Scope, "all">]) || 0)}</span>}
        </button>)}
      </div>
      <div className="modern-search-content">
        {pending && <p className="modern-search-status" role="status">正在搜索…</p>}
        {!pending && error && <p className="modern-search-status" role="status">搜索失败，请重试 <Button variant="outline" size="sm" onClick={() => setAttempt(value => value + 1)}>重试</Button></p>}
        {!pending && !error && data && <p className="modern-search-status" role="status">{data.total ? `搜索结果 ${data.total}` : "没有找到匹配结果"}</p>}
        {!pending && !error && !data && !query.trim() && <p className="modern-search-status" role="status">输入关键词开始搜索</p>}
        <div className="modern-search-results" id="modern-search-results" role="listbox" aria-label="搜索结果">
          {results.map((result, index) => {
            const href = safeHref(result.href);
            if (!href) return null;
            return <a key={`${result.type}-${result.href}-${index}`} id={`modern-search-result-${index}`} className="modern-search-result" role="option" aria-selected={index === active} href={href} onMouseEnter={() => setActive(index)} onClick={closeWithHistory}>
              <span>{resultType[result.type]}{result.type === "vocab" && result.status ? ` · ${statusLabel[result.status] || result.status}` : ""}</span>
              <strong><Highlight text={result.title} query={query} /></strong>
              {result.subtitle && <small>{result.subtitle}</small>}
              {result.text && <span><Highlight text={result.text} query={query} /></span>}
              {result.zh && <span><Highlight text={result.zh} query={query} /></span>}
              {result.context && <span><Highlight text={result.context} query={query} /></span>}
            </a>;
          })}
        </div>
        {!query.trim() && history.length > 0 && <section className="modern-search-history">
          <div><strong>最近搜索</strong><button type="button" onClick={() => { setHistory([]); localStorage.removeItem(HISTORY_KEY); }}>清除搜索历史</button></div>
          <div>{history.map(item => <button key={item} type="button" onClick={() => { setQuery(item); input.current?.focus(); }}>{item}</button>)}</div>
        </section>}
      </div>
      <DialogClose asChild><Button variant="outline" size="sm" aria-label="关闭搜索">关闭</Button></DialogClose>
    </DialogContent>
  </Dialog>;
}

export function useSearchShortcut() {
  useEffect(() => {
    const listener = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        document.querySelector<HTMLButtonElement>(".modern-search-trigger")?.click();
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);
}
