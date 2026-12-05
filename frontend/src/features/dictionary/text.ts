import type { Cue, Mark, Note } from "./types";

export const WORD_RE = /[A-Za-z][A-Za-z'’-]*/g;

export function saveKey(note: Pick<Note, "type" | "en">) {
  return `${note.type === "phrase" ? "p" : "w"}:${note.en}`;
}

export function scopeTags(note: Note, track = "cet6") {
  const scope: Record<string, string[]> = {
    cet4: ["四级", "六级"],
    cet6: ["六级", "考研"],
    ielts: ["雅思", "托福", "IELTS", "TOEFL"],
  };
  const tags = note.tags || (note.note ? note.note.split(" / ") : []);
  const allowed = scope[track] || [];
  return allowed.length ? tags.filter(tag => allowed.includes(tag)) : tags;
}

export function savedSpans(cue: Cue, key: string, wordIndex?: number) {
  const marked = (cue.marks || []).filter(mark => mark.key === key).map(mark => [mark.s, mark.e]);
  if (marked.length) return marked;
  if (wordIndex !== undefined) {
    const match = [...cue.text.matchAll(WORD_RE)][wordIndex];
    if (match) return [[match.index, match.index + match[0].length]];
  }
  const word = key.slice(2).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const found = new RegExp(`(?<![A-Za-z])${word}(?![A-Za-z])`, "i").exec(cue.text);
  return found ? [[found.index, found.index + found[0].length]] : [];
}

export function marksFor(key: string, marks: Mark[] = []) {
  return marks.filter(mark => mark.key === key);
}

export function cueFor(text: string, zh = "", sentenceIndex = 0): Cue {
  return { i: sentenceIndex, text, zh, marks: [], notes: {} };
}
