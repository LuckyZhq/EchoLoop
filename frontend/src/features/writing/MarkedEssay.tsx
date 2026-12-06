import { Fragment } from "react";
import type { Correction } from "./types";

function tokens(text: string) {
  return [...text.matchAll(/[\p{L}\p{N}]+/gu)].map(match => ({
    value: match[0].toLowerCase(),
    start: match.index,
    end: match.index + match[0].length,
  }));
}

export function MarkedEssay({ essay, corrections }: { essay: string; corrections: Correction[] }) {
  const ranges: { start: number; end: number; index: number }[] = [];
  const available = (start: number, end: number) => ranges.every(range => range.end <= start || range.start >= end);
  const source = tokens(essay);
  corrections.forEach(({ original }, index) => {
    const target = original.trim();
    if (!target) return;
    for (let start = essay.indexOf(target); start >= 0; start = essay.indexOf(target, start + 1)) {
      const end = start + target.length;
      if (available(start, end)) {
        ranges.push({ start, end, index });
        return;
      }
    }
    const pattern = tokens(target);
    if (!pattern.length) return;
    for (let i = 0; i <= source.length - pattern.length; i++) {
      const { start } = source[i];
      const { end } = source[i + pattern.length - 1];
      if (available(start, end) && pattern.every((token, offset) => token.value === source[i + offset].value)) {
        ranges.push({ start, end, index });
        return;
      }
    }
  });

  ranges.sort((a, b) => a.start - b.start);
  let cursor = 0;
  return <p className="writing-marked writing-text" lang="en">{ranges.map(({ start, end, index }) => {
    const before = essay.slice(cursor, start);
    cursor = end;
    return <Fragment key={index}>{before}<mark title={corrections[index].better}>
      {essay.slice(start, end)}<sup>{index + 1}</sup>
    </mark></Fragment>;
  })}{essay.slice(cursor)}</p>;
}
