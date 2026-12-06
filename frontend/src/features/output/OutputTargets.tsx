import { useEffect, useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Targets } from "./types";
import "./output.css";

export function useOutputTargets() {
  const [data, setData] = useState<Targets>({ words: [], sentences: [] });
  const [selected, setSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError("");
    void api<Targets>("/api/output/targets?limitWords=5&limitSentences=2", { signal }).then(value => {
      if (signal.aborted) return;
      setData(value);
      setSelected(value.words.map(word => word.en));
    }).catch(reason => { if (!signal.aborted) setError(reason.message); })
      .finally(() => { if (!signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [refresh]);

  return {
    data, selected, loading, error,
    reload: () => setRefresh(previous => previous + 1),
    toggle: (word: string) => setSelected(previous => previous.includes(word) ? previous.filter(item => item !== word) : [...previous, word]),
  };
}

export function OutputTargets({ targets, locked }: { targets: ReturnType<typeof useOutputTargets>; locked: boolean }) {
  const { data, selected, loading, error, reload, toggle } = targets;
  const [expanded, setExpanded] = useState(true);
  const listId = useId();
  return <aside className="output-targets" aria-label="本轮挑战词句">
    <div className="output-actions output-heading">
      <h3><button type="button" aria-expanded={expanded} aria-controls={listId} onClick={() => setExpanded(value => !value)}>
        本轮挑战词句{data.words.length > 0 && <small className="output-meta"> · {data.words.length} 词</small>}
      </button></h3>
      <Button size="xs" variant="outline" disabled={locked || loading} onClick={reload}>换一批</Button>
    </div>
    <div id={listId} className="output-target-list" hidden={!expanded}>
    {loading && <p role="status">正在挑选挑战词句…</p>}
    {error && <p role="alert">{error}</p>}
    {!loading && !error && !data.words.length && !data.sentences.length && <p className="output-meta">收藏一些词或句子后，就可以在这里挑战。</p>}
    <div className="output-actions">
      {data.words.map(word => <label className="output-target" key={word.en}>
        <input type="checkbox" disabled={locked || loading} checked={selected.includes(word.en)} onChange={() => toggle(word.en)} />
        <b lang="en">{word.en}</b>{word.zh && <span>{word.zh}</span>}
      </label>)}
    </div>
    {!!data.sentences.length && <ul className="output-target-sentences">
      {data.sentences.map((item, index) => <li key={index}><span lang="en">{item.text}</span>{item.zh && <p className="output-meta">{item.zh}</p>}</li>)}
    </ul>}
    </div>
  </aside>;
}
