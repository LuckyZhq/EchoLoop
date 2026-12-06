import type { TargetOutcomeData } from "@/features/output/types";

export type Kind = "cet6_essay" | "cet6_trans" | "task2" | "task1" | "letter";
export type WritingTab = Kind | "mine";
export type Scale = "cet15" | "ielts9";

export interface Chart {
  kind: "bar" | "line" | "table";
  title: string;
  unit?: string;
  categories: string[];
  series: { name: string; values: number[] }[];
}

export interface BankTask {
  id: string;
  prompt: string;
  type?: string;
  chart?: Chart;
}

export type Task = BankTask & { kind: Kind };

export interface WritingHistoryItem {
  id: string;
  at: number;
  kind: Kind;
  prompt: string;
  words: number;
  overall?: number | null;
  scale?: Scale;
  scaled?: number | null;
}

export interface WritingInfo {
  tasks: Partial<Record<Exclude<Kind, "letter"> | "letters", BankTask[]>>;
  history: WritingHistoryItem[];
  hasApi: boolean;
  minWords: Record<Kind, number>;
  track: string;
}

export interface Correction {
  original: string;
  better: string;
  why: string;
}

export interface WritingResult extends TargetOutcomeData {
  overall?: number | null;
  scale?: Scale;
  scaled?: number | null;
  summary?: string;
  criteria?: { name: string; band: number | null; comment: string }[];
  strengths?: string[];
  improve?: string[];
  corrections?: Correction[];
  vocabulary?: { instead: string; try: string; why: string }[];
  structure?: string;
  rewrite?: string;
}

export interface WritingEntry {
  id: string;
  at: number;
  kind: Kind;
  taskId: string;
  prompt: string;
  essay: string;
  words: number;
  seconds: number | null;
  chart?: Chart | null;
  result: WritingResult;
}
