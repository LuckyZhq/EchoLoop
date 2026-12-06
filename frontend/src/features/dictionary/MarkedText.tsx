import type { KeyboardEvent, MouseEvent, ReactNode } from "react";
import type { Mark } from "./types";
import { WORD_RE } from "./text";

interface MarkedTextProps {
  text: string;
  marks?: Mark[];
  learning?: Set<string>;
  onWord?: (word: string, index: number, event: MouseEvent<HTMLElement> | KeyboardEvent<HTMLElement>) => void;
  onMark?: (key: string, surface: string, index: number, event: MouseEvent<HTMLElement> | KeyboardEvent<HTMLElement>) => void;
  className?: string;
  wordOffset?: number;
  inline?: boolean;
}

export function MarkedText({ text, marks = [], learning, onWord, onMark, className, wordOffset = 0, inline }: MarkedTextProps) {
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let index = wordOffset;

  const pushWords = (segment: string) => {
    let end = 0;
    for (const match of segment.matchAll(WORD_RE)) {
      const word = match[0];
      if (match.index > end) nodes.push(segment.slice(end, match.index));
      const at = index++;
      const lookup = word.replaceAll("’", "'");
      nodes.push(
        <span
          key={`w:${at}`}
          className={`w${learning?.has(lookup.toLowerCase()) ? " is-learning" : ""}`}
          data-w={lookup}
          data-k={at}
          role="button"
          tabIndex={0}
          onClick={event => onWord?.(lookup, at, event)}
          onKeyDown={event => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              onWord?.(lookup, at, event);
            }
          }}
        >
          {word}
        </span>,
      );
      end = match.index + word.length;
    }
    if (end < segment.length) nodes.push(segment.slice(end));
  };

  const keyActivate = (event: KeyboardEvent<HTMLElement>, run: () => void) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    run();
  };

  for (const mark of [...marks].sort((a, b) => a.s - b.s)) {
    if (mark.s < cursor) continue;
    if (mark.s > cursor) pushWords(text.slice(cursor, mark.s));
    const surface = text.slice(mark.s, mark.e);
    const start = index;
    const inner: ReactNode[] = [];
    let end = 0;
    for (const match of surface.matchAll(WORD_RE)) {
      if (match.index > end) inner.push(surface.slice(end, match.index));
      const at = index++;
      const lookup = match[0].replaceAll("’", "'");
      inner.push(
        <span key={`${mark.key}:${at}`} className={learning?.has(lookup.toLowerCase()) ? "is-learning" : undefined} data-k={at}>{match[0]}</span>,
      );
      end = match.index + match[0].length;
    }
    if (end < surface.length) inner.push(surface.slice(end));
    nodes.push(
      <mark
        key={`mark:${mark.key}:${mark.s}`}
        className={mark.key.startsWith("p:") ? "phrase" : "word"}
        data-key={mark.key}
        role="button"
        tabIndex={0}
        onClick={event => onMark?.(mark.key, surface, start, event)}
        onKeyDown={event => keyActivate(event, () => onMark?.(mark.key, surface, start, event))}
      >
        {inner}
      </mark>,
    );
    cursor = mark.e;
  }
  if (cursor < text.length) pushWords(text.slice(cursor));

  const Tag = inline ? "span" : "div";
  return <Tag className={className}>{nodes}</Tag>;
}
