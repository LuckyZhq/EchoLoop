import { memo, useMemo } from "react";
import { Button } from "@/components/ui/button";
import { MarkedText } from "@/features/dictionary/MarkedText";
import { scopeTags, WORD_RE } from "@/features/dictionary/text";
import type { Mark, Note } from "@/features/dictionary/types";
import { formatMeaningHtml, fmtTime, DICT_PASS } from "@/lib/legacy";
import type { DictationRecord, PlayerCue } from "./types";

type OpenWord = (cue: PlayerCue, anchor: HTMLElement, word: string, index: number, note?: Note) => void;

const STAR = "M12 3.7l2.6 5.3 5.8.85-4.2 4.1 1 5.75L12 17l-5.2 2.7 1-5.75-4.2-4.1 5.8-.85z";

export function SentenceStar({ saved, onClick }: { saved: boolean; onClick: () => void }) {
  return <button className="player-star" type="button" onClick={onClick}
    aria-label={saved ? "取消收藏这句" : "收藏这句"} aria-pressed={saved}>
    <svg viewBox="0 0 24 24" aria-hidden="true" fill={saved ? "currentColor" : "none"}
      stroke="currentColor" strokeWidth="1.8"><path d={STAR} /></svg>
  </button>;
}

interface SubtitleProps {
  cue: PlayerCue;
  marks: Mark[];
  learning: Set<string>;
  openWord: OpenWord;
}

function glossGroups(cue: PlayerCue) {
  const words = [...cue.text.matchAll(WORD_RE)];
  const groups: { start: number; end: number; index: number; zh?: string; phrase?: number }[] = [];
  if (words[0]?.index) groups.push({ start: 0, end: words[0].index, index: 0 });
  words.forEach((word, index) => {
    const start = word.index;
    const end = words[index + 1]?.index ?? cue.text.length;
    const phrase = cue.seg?.findIndex(part => part.s <= start && start + word[0].length <= part.e) ?? -1;
    const previous = groups.at(-1);
    if (phrase >= 0 && previous?.phrase === phrase) previous.end = end;
    else groups.push({ start, end, index, zh: phrase >= 0 ? cue.seg?.[phrase].zh : cue.gl?.[index], phrase });
  });
  return groups;
}

export function SubtitleText({ cue, marks, learning, gloss, openWord }: SubtitleProps & { gloss?: boolean }) {
  const groups = useMemo(() => gloss ? glossGroups(cue) : [], [cue, gloss]);
  const props: Pick<React.ComponentProps<typeof MarkedText>, "learning" | "onWord" | "onMark"> = {
    learning,
    onWord: (word, index, event) => openWord(cue, event.currentTarget, word, index),
    onMark: (key, surface, index, event) => openWord(cue, event.currentTarget, surface, index, cue.notes[key]),
  };
  return groups.length ? <div className="player-interlinear" lang="en">
    {groups.map(group => <span className="player-gloss" key={group.start}>
      <MarkedText {...props} inline wordOffset={group.index} text={cue.text.slice(group.start, group.end)}
        marks={marks.filter(mark => mark.s < group.end && mark.e > group.start).map(mark => ({
          ...mark, s: Math.max(0, mark.s - group.start), e: Math.min(group.end, mark.e) - group.start,
        }))} />
      <small title={group.zh ? (group.phrase ?? -1) >= 0 ? "短语对照：模型翻译" : "单词释义：词典直译" : undefined}>{group.zh}</small>
    </span>)}
  </div> : <MarkedText {...props} text={cue.text} marks={marks} />;
}

export function CueTranslation({ cue }: { cue: PlayerCue }) {
  return cue.zh?.trim() ? <p className="player-zh">{cue.zh}{cue.zhLow && <abbr title="离线翻译可能不准，以英文为准">?</abbr>}</p> : null;
}

export const TranscriptRow = memo(function TranscriptRow({
  cue, marks, learning, openWord, active, concealed, translation, score, revealed, saved, onSeek, onSave,
}: SubtitleProps & {
  active: boolean;
  concealed: boolean;
  translation: boolean;
  score?: DictationRecord;
  revealed: boolean;
  saved: boolean;
  onSeek: (cue: PlayerCue) => void;
  onSave: (cue: PlayerCue) => void;
}) {
  return <li id={`player-cue-${cue.i}`} className="player-cue" data-active={active} data-cue={cue.i} aria-current={active ? "true" : undefined}
    onClick={event => {
      if (!(event.target instanceof Element) || event.target.closest("button, [role=button]") ||
          window.getSelection()?.toString().trim()) return;
      onSeek(cue);
    }}>
    <div className="player-cue-actions">
      <button type="button" className="player-timestamp" onClick={() => onSeek(cue)} aria-label={`播放 ${fmtTime(cue.start)} 的字幕`}>{fmtTime(cue.start)}</button>
      {!concealed && <SentenceStar saved={saved} onClick={() => onSave(cue)} />}
      {score && <span className={score.score >= DICT_PASS ? "good" : "bad"}>{Math.round(score.score * 100)}%</span>}
      {!score && revealed && <span>已查看</span>}
    </div>
    {concealed ? <span className="player-hidden-cue">听写中，字幕已隐藏</span> : <div className="player-cue-copy">
      <div lang="en"><SubtitleText cue={cue} marks={marks} learning={learning} openWord={openWord} /></div>
      {translation && <CueTranslation cue={cue} />}
    </div>}
  </li>;
});

export function VocabularyNote({ note, track, saved, onOpen, onSave }: {
  note: Note; track: string; saved: boolean; onOpen: (anchor: HTMLElement) => void; onSave: () => void;
}) {
  const tags = scopeTags(note, track);
  return <div className="player-vocab-note">
    <div className="player-note-head">
      <button type="button" className="word-link" onClick={event => onOpen(event.currentTarget)} lang="en">{note.en}</button>
      {note.phonetic && <span className="phonetic">/{note.phonetic}/</span>}
      {note.pos && <span>{note.pos}</span>}
      {tags.map(tag => <span key={tag} className="exam-tag">{tag}</span>)}
      <Button size="xs" variant="ghost" aria-pressed={saved} onClick={onSave}>{saved ? "已收藏" : "收藏"}</Button>
    </div>
    <div dangerouslySetInnerHTML={{ __html: formatMeaningHtml(note.zh || "") }} />
  </div>;
}
