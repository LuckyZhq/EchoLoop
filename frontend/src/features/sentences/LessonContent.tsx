import { Badge } from "@/components/ui/page";
import { formatMeaningHtml } from "@/lib/legacy";
import { cueFor } from "@/features/dictionary/text";
import type { Cue, Note } from "@/features/dictionary/types";

export interface Lesson {
  source?: "local" | "api";
  cached?: boolean;
  sentence?: string;
  translation?: string;
  structure: Array<{ segment: string; role: string }>;
  vocabulary: Array<{
    word: string;
    lemma: string;
    pos?: string;
    meaning: string;
    tags?: string[];
    phonetic?: string;
  }>;
  expressions: Array<{ phrase: string; explanation: string }>;
}

export function lessonCue(text: string, zh: string, lesson: Lesson | null, sentenceIndex = 0): Cue {
  const cue = cueFor(text, zh, sentenceIndex);
  cue.notes = {};
  for (const word of lesson?.vocabulary || []) {
    cue.notes[`w:${word.word}`] = {
      type: "word",
      en: word.word,
      zh: word.meaning,
      pos: word.pos,
      phonetic: word.phonetic,
      tags: word.tags || [],
      lemma: word.lemma || word.word,
      lookup: true,
    };
  }
  for (const phrase of lesson?.expressions || []) {
    cue.notes[`p:${phrase.phrase}`] = { type: "phrase", en: phrase.phrase, zh: phrase.explanation };
  }
  return cue;
}

export function LessonContent({
  lesson,
  onWord,
  saved,
  onToggleExpression,
}: {
  lesson: Lesson;
  onWord: (note: Note, anchor: HTMLElement) => void;
  saved: Set<string>;
  onToggleExpression: (phrase: string, explanation: string) => void;
}) {
  return <div className="lesson-content">
    <section><h3>句子结构</h3><div className="lesson-structure">{lesson.structure.map((part, index) => <div key={index}><b>{part.segment}</b><span>{part.role}</span></div>)}</div></section>
    <section><h3>重点词汇</h3>{lesson.vocabulary.length ? <div className="lesson-cards">{lesson.vocabulary.map((word, index) => {
      const note = lessonCue("", "", lesson).notes?.[`w:${word.word}`];
      return <div className="lesson-card" key={`${word.lemma}-${index}`}><div><button type="button" className="word-link" title="查看释义与收藏" onClick={event => note && onWord(note, event.currentTarget)}>{word.word}</button>{word.phonetic && <span className="phonetic">/{word.phonetic}/</span>}{word.pos && <Badge>{word.pos}</Badge>}</div><p>{word.meaning}</p>{!!word.tags?.length && <small>{word.tags.join(" · ")}</small>}</div>;
    })}</div> : <p className="text-sm text-muted-foreground">这句没有额外的重点词。</p>}</section>
    <section><h3>重点搭配</h3>{lesson.expressions.length ? <div className="lesson-cards">{lesson.expressions.map((expression, index) => {
      const isSaved = saved.has(expression.phrase.toLowerCase());
      return <div className="lesson-card" key={index}><div><strong>{expression.phrase}</strong><button type="button" className={`lesson-save${isSaved ? " is-saved" : ""}`} title={isSaved ? "取消收藏短语" : "收藏短语"} aria-label={isSaved ? "取消收藏短语" : "收藏短语"} aria-pressed={isSaved} onClick={() => onToggleExpression(expression.phrase, expression.explanation)}><svg viewBox="0 0 24 24" aria-hidden="true" fill={isSaved ? "currentColor" : "none"} stroke="currentColor" strokeWidth={isSaved ? 0 : 1.8} strokeLinejoin="round"><path d="M12 3.7l2.6 5.3 5.8.85-4.2 4.1 1 5.75L12 17l-5.2 2.7 1-5.75-4.2-4.1 5.8-.85z" /></svg></button></div><p dangerouslySetInnerHTML={{ __html: formatMeaningHtml(expression.explanation) }} /></div>;
    })}</div> : <p className="text-sm text-muted-foreground">这句没有固定搭配。</p>}</section>
    {lesson.source && <p className="text-xs text-muted-foreground">来源：{lesson.source === "api" ? "API 模型" : "本地规则"}{lesson.cached ? " · 已缓存" : ""}</p>}
  </div>;
}
