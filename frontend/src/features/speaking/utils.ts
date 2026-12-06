import { api } from "@/lib/api";
import type { Exam, Part, Question, QuestionBank, Recognition } from "./types";

export function readSpeakingPref(key: string, fallback: string) {
  try { return localStorage.getItem(key) || fallback; } catch { return fallback; }
}
export function writeSpeakingPref(key: string, value: string) {
  try { localStorage.setItem(key, value); } catch { /* preferences are optional */ }
}

export function recognize(blob: Blob, signal: AbortSignal) {
  return api<Recognition>("/api/speaking/recognize", {
    method: "POST", body: blob, signal, headers: { "Content-Type": blob.type || "audio/webm" },
  });
}

const choose = <T,>(list: T[]) => list[Math.floor(Math.random() * list.length)];
export function randomQuestion(bank: QuestionBank, exam: Exam, part: Part): Question | null {
  const cet = exam === "cet6" ? bank.cet6 : undefined;
  const actualExam = cet ? "cet6" : "ielts";
  if (part === 1) {
    const topic = choose(cet ? cet.qa : bank.part1);
    return topic?.questions.length ? { exam: actualExam, part, topic: topic.topic, list: topic.questions, index: 0 } : null;
  }
  const card = choose(cet ? cet.presentation : bank.part2);
  if (!card) return null;
  return part === 2 ? { exam: actualExam, part, card } : followUp({ exam: actualExam, part: 2, card });
}

export function followUp(question: Extract<Question, { part: 2 }>): Question | null {
  const { card, exam } = question;
  const list = exam === "cet6" ? card.followup : card.part3;
  return list?.length ? { exam, part: 3, topic: card.card, list, index: 0 } : null;
}

export function questionText(question: Question) {
  if (question.part !== 2) return question.list[question.index];
  const { card } = question;
  return `${card.card} You should say: ${card.points.join("; ")}; ${card.explain}`;
}

export function answerLimit(question: Question) {
  if (question.part === 1) return 45;
  return question.part === 2 && question.exam === "ielts" ? 120 : 90;
}
