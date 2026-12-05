import { api } from "@/lib/api";
import type { Lesson } from "@/features/sentences/LessonContent";
import type { ReaderLesson, ReaderUnit } from "./types";

const cache = new Map<string, ReaderLesson>();

function key(unit: ReaderUnit, sentenceIndex: number, text: string, engine: string) {
  return `${unit.id}:${sentenceIndex}:${engine}:${text.length}`;
}

export async function analyzeReaderSentence({
  unit,
  sentenceIndex,
  text,
  engine,
  force = false,
}: {
  unit: ReaderUnit;
  sentenceIndex: number;
  text: string;
  engine: "local" | "api";
  force?: boolean;
}): Promise<ReaderLesson> {
  const cacheKey = key(unit, sentenceIndex, text, engine);
  if (!force && cache.has(cacheKey)) return cache.get(cacheKey)!;
  const result = await api<ReaderLesson>("/api/sentence/analyze", {
    method: "POST",
    body: JSON.stringify({
      articleId: unit.id,
      index: sentenceIndex,
      text,
      sentence: text,
      engine,
      force,
    }),
  });
  cache.set(cacheKey, result);
  return result;
}

export function asLesson(value: ReaderLesson, sentence: string, translation?: string): Lesson {
  return {
    ...value,
    source: value.source === "api" || value.source === "local" ? value.source : undefined,
    sentence,
    translation: value.translation || translation,
    structure: Array.isArray(value.structure) ? value.structure : [],
    vocabulary: Array.isArray(value.vocabulary) ? value.vocabulary.map(item => ({
      ...item,
      lemma: item.lemma || item.word,
      meaning: item.meaning || "",
    })) : [],
    expressions: Array.isArray(value.expressions) ? value.expressions.map(item => ({
      ...item,
      explanation: item.explanation || item.meaning || "",
    })) : [],
  };
}
