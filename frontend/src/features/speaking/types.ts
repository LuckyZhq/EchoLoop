export type SpeakingTab = "shadow" | "test" | "history";
export type Source = "video" | "passage";
export type Exam = "cet6" | "ielts";
export type Part = 1 | 2 | 3;

export type Sentence = { text: string; zh?: string; title: string } & (
  { source: "video"; media: string; start: number; end: number } |
  { source: "passage"; level?: string }
);

export interface Delivery {
  words: number;
  seconds: number;
  wpm: number;
  pauses: number;
  longestPause: number;
  fillers: number;
  unclear?: string[];
  distinct: number;
}

export interface Recognition {
  text: string;
  rec: string;
  engine?: "local" | "cloud";
  stats: Delivery;
}

export interface CueCard {
  card: string;
  points: string[];
  explain: string;
  followup?: string[];
  part3?: string[];
}
export interface Topic { topic: string; questions: string[] }
export interface QuestionBank {
  part1: Topic[];
  part2: CueCard[];
  cet6?: { qa: Topic[]; presentation: CueCard[] };
}
export type Question = { exam: Exam } & (
  { part: 2; card: CueCard } |
  { part: 1 | 3; topic: string; list: string[]; index: number }
);

export interface Feedback {
  scale?: "cet15" | "ielts9";
  overall?: number | null;
  grade?: string | null;
  criteria?: { name: string; band: number | null; comment: string }[];
  strengths?: string[];
  improve?: string[];
  corrections?: { original: string; better: string; why: string }[];
  vocabulary?: { instead: string; try: string; why: string }[];
  sample?: string;
  usedTargetWords?: { word: string; matched: string }[];
  missedTargetWords?: string[];
}

export interface TestEntry {
  id?: string;
  at: number;
  mode?: Exam;
  part: Part;
  question: string;
  transcript: string;
  rec?: string;
  stats?: Delivery;
  result?: Feedback;
}
export interface Overview {
  shadowCount: number;
  shadowToday: number;
  shadowAverage: number | null;
  tests: TestEntry[];
  videoSentences: boolean;
}
export interface SpeakingInfo extends Overview {
  hasApi: boolean;
  recognizer: "local" | "cloud";
  track: string;
  questions: QuestionBank;
}
export interface Targets {
  words: { en: string; zh?: string }[];
  sentences: { text: string; zh?: string }[];
}
