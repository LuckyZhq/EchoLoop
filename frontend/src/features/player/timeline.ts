import { WORD_RE } from "@/features/dictionary/text";
import type { PlayerCue } from "./types";

export function indexAt(starts: readonly number[], time: number, tolerance = 0) {
  let first = 0, end = starts.length;
  while (first < end) {
    const mid = (first + end) >>> 1;
    if (starts[mid] <= time + tolerance) first = mid + 1;
    else end = mid;
  }
  return first - 1;
}

export function wordStarts(cue: PlayerCue) {
  const words = [...cue.text.matchAll(WORD_RE)];
  const timings = [cue.wt?.map(word => word[0]), cue.words?.map(word => word.start)];
  const actual = timings.find(times => times?.length === words.length &&
    times.every((time, index) => Number.isFinite(time) && (!index || time >= times[index - 1])));
  if (actual) return actual;
  const duration = Math.max(0.1, cue.end - cue.start);
  return words.map(word => cue.start + duration * word.index / cue.text.length);
}
