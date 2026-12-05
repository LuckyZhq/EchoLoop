import { memo, useEffect, useRef, useState, type ReactNode } from "react";
import type { useDictionary } from "@/features/dictionary/useDictionary";
import type { Note, Source } from "@/features/dictionary/types";
import { ConnectedLine, type CSData, type Payload, type Rule } from "@/features/knowledge/ConnectedLine";
import type { ReaderCue, ReaderHighlight, ReaderMark } from "../types";
import { segmentText } from "../text";

const STAR = "M12 3.7l2.6 5.3 5.8.85-4.2 4.1 1 5.75L12 17l-5.2 2.7 1-5.75-4.2-4.1 5.8-.85z";

interface Props {
  cue: ReaderCue;
  marks: ReaderMark[];
  highlights: ReaderHighlight[];
  dictionary: ReturnType<typeof useDictionary>;
  source: Source;
  selected: boolean;
  sentenceSaved: boolean;
  showTranslation: boolean;
  showConnectedSpeech: boolean;
  connectedSpeechData?: CSData;
  connectedSpeechPayload: Payload | null;
  onSelect: (cue: ReaderCue) => void;
  onWord: (anchor: HTMLElement, word: string, cue: ReaderCue) => void;
  onNote: (anchor: HTMLElement, note: Note, cue: ReaderCue) => void;
  onHighlight: (highlight: ReaderHighlight, anchor: HTMLElement) => void;
  onLesson: (cue: ReaderCue) => void;
  onSpeak: (cue: ReaderCue) => void;
  onCopy: (cue: ReaderCue) => void;
  onToggleSentence: (cue: ReaderCue) => void;
  onConnectedSpeech: (cue: ReaderCue) => void;
  onRule: (rule: Rule) => void;
  onLayoutChange?: () => void;
}

function noteFor(cue: ReaderCue, mark: ReaderMark): Note | null {
  const raw = cue.notes?.[mark.key];
  if (!raw) return null;
  return {
    type: raw.type || (mark.type === "phrase" ? "phrase" : "word"),
    en: raw.en || mark.key.replace(/^[wp]:/, ""),
    zh: raw.zh,
    phonetic: raw.phonetic,
    tags: raw.tags,
    note: raw.note,
    pos: raw.pos,
    lemma: raw.lemma,
  };
}

export const ReaderSentence = memo(function ReaderSentence({
  cue,
  marks,
  highlights,
  dictionary,
  source,
  selected,
  sentenceSaved,
  showTranslation,
  showConnectedSpeech,
  connectedSpeechData,
  connectedSpeechPayload,
  onSelect,
  onWord,
  onNote,
  onHighlight,
  onLesson,
  onSpeak,
  onCopy,
  onToggleSentence,
  onConnectedSpeech,
  onRule,
  onLayoutChange,
}: Props) {
  const [translationOpen, setTranslationOpen] = useState(showTranslation);
  const [connectedSpeechOpen, setConnectedSpeechOpen] = useState(false);
  const firstLayout = useRef(true);
  useEffect(() => setTranslationOpen(showTranslation), [showTranslation]);
  useEffect(() => {
    if (firstLayout.current) {
      firstLayout.current = false;
      return;
    }
    onLayoutChange?.();
  }, [translationOpen, onLayoutChange]);

  const segments = segmentText(cue.text, marks, highlights);
  const showZh = Boolean(cue.zh && translationOpen);
  const showCs = Boolean(connectedSpeechData && connectedSpeechPayload && (connectedSpeechOpen || showConnectedSpeech));

  return <div
    className={`reader-sentence${selected ? " is-selected" : ""}`}
    id={`s${cue.i}`}
    data-cue={cue.i}
    onMouseDown={() => onSelect(cue)}
    aria-current={selected ? "true" : undefined}
  >
    <div className="reader-sentence-en">
      {segments.map((segment, index) => {
        let node: ReactNode = segment.text;
        if (segment.mark) {
          const note = noteFor(cue, segment.mark);
          node = <mark
            className={`reader-mark${segment.mark.type === "phrase" ? " is-phrase" : ""}`}
            data-s={segment.mark.s}
            data-e={segment.mark.e}
            data-mark-key={segment.mark.key}
            title={note?.zh || "查看词义"}
            onClick={event => {
              if (!note) return;
              event.stopPropagation();
              onNote(event.currentTarget, note, cue);
            }}
          >{node}</mark>;
        } else if (segment.word) {
          node = <button
            type="button"
            className={`reader-word${dictionary.saved.has(segment.text.toLowerCase()) ? " is-saved" : ""}`}
            data-s={segment.word.start}
            data-e={segment.word.end}
            onClick={event => {
              if (window.getSelection()?.toString().trim()) return;
              onWord(event.currentTarget, segment.text, cue);
            }}
          >{node}</button>;
        } else {
          node = <span data-s={segment.start} data-e={segment.end}>{node}</span>;
        }
        if (segment.highlight) {
          node = <mark
            className={`reader-highlight hl-${segment.highlight.color || "yellow"}`}
            data-s={segment.highlight.start}
            data-e={segment.highlight.end}
            data-highlight-id={segment.highlight.id}
            title={segment.highlight.note || "编辑标注"}
            onClick={event => {
              if ((event.target as HTMLElement).closest("[data-mark-key]")) return;
              event.stopPropagation();
              onHighlight(segment.highlight!, event.currentTarget);
            }}
          >{node}</mark>;
        }
        return <span className="reader-fragment" key={`${segment.start}-${segment.end}-${index}`}>{node}</span>;
      })}
    </div>
    {showZh && <p className="reader-zh">{cue.zh}</p>}
    {showCs && connectedSpeechData && connectedSpeechPayload && <div className="reader-cs"><ConnectedLine data={connectedSpeechData} payload={connectedSpeechPayload} onRule={onRule} /></div>}
    <div className="reader-sentence-actions" aria-label="句子操作">
      <button type="button" aria-label="显示本句译文" aria-pressed={translationOpen} onClick={() => setTranslationOpen(value => !value)}>译</button>
      <button type="button" aria-label="显示本句语流音变" aria-pressed={connectedSpeechOpen} onClick={() => {
        setConnectedSpeechOpen(value => !value);
        onConnectedSpeech(cue);
      }}>连读</button>
      <button type="button" aria-label="朗读本句" onClick={() => onSpeak(cue)}>读</button>
      <button type="button" aria-label="单句精讲" onClick={() => onLesson(cue)}>解析</button>
      <button type="button" aria-label="复制句子" onClick={() => onCopy(cue)}>复制</button>
      <button
        type="button"
        className={`reader-sentence-star${sentenceSaved ? " is-saved" : ""}`}
        aria-label={sentenceSaved ? "取消收藏这句" : "收藏这句"}
        aria-pressed={sentenceSaved}
        onClick={() => onToggleSentence(cue)}
      ><svg viewBox="0 0 24 24" aria-hidden="true" fill={sentenceSaved ? "currentColor" : "none"} stroke="currentColor" strokeWidth={sentenceSaved ? 0 : 1.8} strokeLinejoin="round"><path d={STAR} /></svg></button>
    </div>
  </div>;
});
