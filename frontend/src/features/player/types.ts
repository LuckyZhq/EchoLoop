import type { Cue } from "@/features/dictionary/types";
import type { ReaderCue } from "@/features/reader/types";

export interface VideoCue extends ReaderCue {
  start: number;
  end: number;
  zhLow?: boolean;
  wt?: [number, number][];
  words?: { start: number }[];
}

export interface PlayerCue extends VideoCue, Cue {
  marks: NonNullable<Cue["marks"]>;
  notes: NonNullable<Cue["notes"]> & NonNullable<VideoCue["notes"]>;
}

export interface VideoData {
  title: string;
  video: string;
  poster?: string;
  uploader?: string;
  url?: string;
  duration?: number;
  subtitleSource?: string;
  preview?: { full: number };
  lang?: string;
  translator?: string;
  translatorModel?: string;
  translation_status?: string;
  translation_fallback_reason?: string;
  cues: VideoCue[];
}

export interface DictationRecord {
  score: number;
  best: number;
  tries: number;
  typed?: string;
}
export type DictationRecords = Record<number, DictationRecord>;
