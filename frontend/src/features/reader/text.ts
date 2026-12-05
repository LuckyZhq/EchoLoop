import type { Cue, Note } from "@/features/dictionary/types";
import { scopeTags } from "@/features/dictionary/text";
import type { ReaderCue, ReaderHighlight, ReaderMark, ReaderNote, ReaderUnit } from "./types";

export const WORD_RE = /[A-Za-z][A-Za-z'’-]*/g;

export interface ReaderProfile {
  markRange?: { lo: number; hi: number; perCue: number };
  known?: string[];
  mature?: string[];
  track?: string;
  [key: string]: unknown;
}

export function normalizeCue(cue: ReaderCue, index: number): ReaderCue {
  return {
    ...cue,
    i: Number.isInteger(cue.i) ? cue.i : index,
    p: Number.isInteger(cue.p) ? cue.p : 0,
    text: String(cue.text || ""),
    marks: Array.isArray(cue.marks) ? cue.marks : [],
    notes: cue.notes && typeof cue.notes === "object" ? cue.notes : {},
  };
}

export function normalizeUnit(unit: ReaderUnit): ReaderUnit & { cues: ReaderCue[] } {
  const cues = (unit.sentences || []).map(normalizeCue);
  const paragraphs = Array.isArray(unit.paragraphs) && unit.paragraphs.length
    ? unit.paragraphs
    : groupParagraphs(cues);
  return { ...unit, cues, paragraphs };
}

export function toDictionaryCue(cue: ReaderCue): Cue {
  const notes: Record<string, Note> = {};
  for (const [key, note] of Object.entries(cue.notes || {})) {
    notes[key] = {
      ...note,
      type: note.type || (key.startsWith("p:") ? "phrase" : "word"),
      en: note.en || key.slice(2),
    };
  }
  return { ...cue, notes };
}

function groupParagraphs(cues: ReaderCue[]) {
  const groups = new Map<number, string[]>();
  for (const cue of cues) {
    const key = Number.isInteger(cue.p) ? cue.p! : 0;
    groups.set(key, [...(groups.get(key) || []), cue.text]);
  }
  return [...groups.values()].map(parts => parts.join(" "));
}

export function wordCount(cues: ReaderCue[]) {
  return cues.reduce((sum, cue) => sum + (cue.text.match(WORD_RE)?.length || 0), 0);
}

export function markRangeFor(profile: ReaderProfile) {
  if (profile.markRange) return profile.markRange;
  const track = String(profile.track || "cet6");
  const ielts = track === "ielts";
  const lo = ielts ? 3500 : 4500;
  const hi = lo + 1500;
  return { lo, hi, perCue: 2 };
}

export function visibleMarks(cue: ReaderCue, profile: ReaderProfile): ReaderMark[] {
  const marks = cue.marks || [];
  const range = markRangeFor(profile);
  const known = new Set([...(profile.known || []), ...(profile.mature || [])].map(word => word.toLowerCase()));
  const note = (key: string): ReaderNote => cue.notes?.[key] || {};
  const order = (key: string) => note(key).rank || 9000;
  const words = [...new Set(marks.filter(mark => mark.type === "word").map(mark => mark.key))]
    .filter(key => {
      const item = cue.notes?.[key];
      if (!item) return false;
      if (known.has(String(item.en || key).toLowerCase())) return false;
      if (item.rank === undefined) return true;
      const rank = item.rank || (item.exam || item.ielts || item.cet6 || item.cet4 ? 9000 : 0);
      return rank > range.lo && rank <= range.hi && scopeTags(item as Note, String(profile.track || "cet6")).length > 0;
    })
    .sort((a, b) => order(a) - order(b))
    .slice(0, range.perCue);
  const keep = new Set(words);
  return marks.filter(mark => mark.type !== "word" || keep.has(mark.key));
}

export interface TextSegment {
  start: number;
  end: number;
  text: string;
  word?: { start: number; end: number };
  mark?: ReaderMark;
  highlight?: ReaderHighlight;
}

export function wordSpans(text: string) {
  return [...text.matchAll(WORD_RE)].map(match => ({
    start: match.index ?? 0,
    end: (match.index ?? 0) + match[0].length,
  }));
}

export function segmentText(text: string, marks: ReaderMark[], highlights: ReaderHighlight[]): TextSegment[] {
  const words = wordSpans(text);
  const cuts = new Set<number>([0, text.length]);
  for (const mark of marks) {
    cuts.add(clamp(mark.s, 0, text.length));
    cuts.add(clamp(mark.e, 0, text.length));
  }
  for (const highlight of highlights) {
    cuts.add(clamp(highlight.start, 0, text.length));
    cuts.add(clamp(highlight.end, 0, text.length));
  }
  for (const word of words) {
    cuts.add(word.start);
    cuts.add(word.end);
  }
  const points = [...cuts].filter(point => point >= 0 && point <= text.length).sort((a, b) => a - b);
  const segments: TextSegment[] = [];
  for (let index = 0; index < points.length - 1; index++) {
    const start = points[index];
    const end = points[index + 1];
    if (start >= end) continue;
    const mark = [...marks].reverse().find(item => item.s <= start && item.e >= end);
    const highlight = [...highlights]
      .sort((a, b) => (a.createdAt || 0) - (b.createdAt || 0))
      .reverse()
      .find(item => item.start <= start && item.end >= end);
    const word = words.find(item => item.start <= start && item.end >= end);
    segments.push({ start, end, text: text.slice(start, end), word, mark, highlight });
  }
  return segments;
}

export function clamp(value: number, min: number, max: number) {
  return Math.max(min, Math.min(max, value));
}

export function normalizeHighlights(highlights: ReaderHighlight[], cues: ReaderCue[]) {
  return highlights.flatMap(highlight => {
    const cue = cues[highlight.cueIndex];
    if (!cue || !Number.isInteger(highlight.cueIndex)) return [];
    const start = clamp(Number(highlight.start) || 0, 0, cue.text.length);
    const end = clamp(Number(highlight.end) || 0, 0, cue.text.length);
    return end > start ? [{ ...highlight, start, end }] : [];
  });
}

export function mergeRanges(ranges: Array<{ start: number; end: number }>) {
  const sorted = [...ranges].sort((a, b) => a.start - b.start || a.end - b.end);
  const result: Array<{ start: number; end: number }> = [];
  for (const range of sorted) {
    const last = result[result.length - 1];
    if (last && range.start <= last.end) last.end = Math.max(last.end, range.end);
    else result.push({ ...range });
  }
  return result;
}

export function pageForSentence(pages: Array<{ start: number; end: number }>, cueIndex: number) {
  return pages.findIndex(page => cueIndex >= page.start && cueIndex <= page.end);
}

export function percentage(value: number, total: number) {
  return total > 0 ? Math.round((value / total) * 100) : 0;
}
