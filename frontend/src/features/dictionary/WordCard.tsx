import { useState } from "react";
import { formatMeaningHtml, speak } from "@/lib/legacy";
import type { useDictionary } from "./useDictionary";
import type { Cue, Note, Source } from "./types";
import { saveKey, scopeTags } from "./text";
import { MdxPanel } from "./MdxPanel";

const STAR = "M12 3.7l2.6 5.3 5.8.85-4.2 4.1 1 5.75L12 17l-5.2 2.7 1-5.75-4.2-4.1 5.8-.85z";

type Dictionary = ReturnType<typeof useDictionary>;

interface WordCardProps {
  note: Note;
  cue: Cue;
  source: Source;
  wordIndex?: number;
  dictionary: Dictionary;
  onClose: () => void;
  onNotice?: (message: string) => void;
}

export function WordCard({ note, cue, source, wordIndex, dictionary, onClose, onNotice }: WordCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [entries, setEntries] = useState(note.mdx || []);
  const [mdxError, setMdxError] = useState("");
  const lower = note.en.toLowerCase();
  const saved = dictionary.saved.has(lower);
  const learning = dictionary.learning.get(lower);
  const busy = dictionary.saving.includes(lower);
  const tags = scopeTags(note, dictionary.track);
  const canMdx = note.hasMdx ?? dictionary.profile.hasMdx ?? dictionary.hasMdx;

  const loadMdx = async () => {
    setLoading(true);
    setMdxError("");
    try { setEntries(await dictionary.lookupMdx(note)); }
    catch { setMdxError("查询本地词典失败，请稍后重试"); }
    finally { setLoading(false); }
  };

  const toggleMdx = () => {
    if (expanded) { setExpanded(false); return; }
    setExpanded(true);
    if (!entries.length && !loading) void loadMdx();
  };

  const toggleSaved = async () => {
    try {
      const next = await dictionary.toggleSaved(note, cue, source, wordIndex);
      if (next !== null) onNotice?.(next ? "已收藏" : "已取消收藏");
    } catch (reason) {
      onNotice?.(String((reason as Error).message || reason));
    }
  };

  const markKnown = async () => {
    try {
      await dictionary.markKnown(note.lemma || note.en);
      onClose();
    } catch (reason) {
      onNotice?.(String((reason as Error).message || reason));
    }
  };

  return <div className={`word-card ${note.type}`} data-testid="word-card">
    <div className="wc-head">
      <b>{note.en}</b>
      {note.phonetic && <span className="wc-phonetic">/{note.phonetic}/</span>}
      <span className={`wc-badge ${note.type}`}>{note.type === "phrase" ? "重点短语" : "查词"}</span>
      <span className="wc-actions">
        <button type="button" className="wc-icon" title="发音" onClick={() => void speak(note.en)}>🔊</button>
        {note.type === "word" && !note.lookup && <button type="button" className="wc-icon" title="以后不再标出这个词" onClick={() => void markKnown()}>✓ 认识</button>}
        <button
          type="button"
          className={`wc-icon${saved ? " is-saved" : ""}`}
          data-save={saveKey(note)}
          aria-pressed={saved}
          disabled={busy}
          onClick={() => void toggleSaved()}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true" fill={saved ? "currentColor" : "none"} stroke="currentColor" strokeWidth={saved ? 0 : 1.8} strokeLinejoin="round"><path d={STAR} /></svg>
          <span>{saved ? "已收藏" : "收藏"}</span>
        </button>
      </span>
    </div>
    <div className="wc-meaning" dangerouslySetInnerHTML={{ __html: formatMeaningHtml(note.zh || "（词典里没有找到）") }} />
    {learning && <div className="learning-meta">在学词 · {(learning.srs?.reps || 0) > 0 ? `已复习 ${learning.srs?.reps} 次` : "待复习"}</div>}
    {tags.length > 0 && <div className="tagrow">{tags.map(tag => <span className="exam-tag" key={tag}>{tag}</span>)}</div>}
    {canMdx && <div className="mdx-section">
      <div className="mdx-toggle-row">
        <button type="button" className="mdx-toggle-btn" aria-expanded={expanded} onClick={toggleMdx}>
          <span>英英释义</span>
          <span aria-hidden="true">{expanded ? "▴" : "▾"}</span>
        </button>
      </div>
      {expanded && <div className="mdx-panel">
        {loading ? <p className="mdx-empty">正在查询本地词典…</p>
          : mdxError ? <div className="mdx-empty"><p>{mdxError}</p><button type="button" className="mdx-retry" onClick={() => void loadMdx()}>重试</button></div>
            : <MdxPanel entries={entries} note={note} />}
      </div>}
    </div>}
  </div>;
}
