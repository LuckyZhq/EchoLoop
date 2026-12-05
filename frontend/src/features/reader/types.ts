import type { Mark } from "@/features/dictionary/types";

export interface ReaderMark extends Mark {
  type?: "word" | "phrase";
}

export interface ReaderNote {
  type?: "word" | "phrase";
  en?: string;
  zh?: string;
  phonetic?: string;
  tags?: string[];
  note?: string;
  pos?: string;
  lemma?: string;
  rank?: number;
  exam?: boolean;
  cet4?: boolean;
  cet6?: boolean;
  ielts?: boolean;
}

export interface ReaderSegment {
  s: number;
  e: number;
  role?: string;
  zh?: string;
}

export interface ReaderCue {
  i: number;
  p?: number;
  text: string;
  zh?: string;
  marks?: ReaderMark[];
  notes?: Record<string, ReaderNote>;
  gl?: string[];
  seg?: ReaderSegment[];
}

export interface ReaderImage {
  url?: string;
  local_path?: string;
  caption?: string;
  after_paragraph?: number;
}

export interface ReaderBook {
  id?: string;
  title?: string;
  zhTitle?: string;
  author?: string;
  description?: string;
  firstPublishedYear?: number | string | null;
  originalLanguage?: string;
  textLanguage?: string;
  translator?: string;
  cover?: string;
  totalChapters?: number;
  section?: "frontmatter" | "body" | "backmatter" | "hidden";
  displayTitle?: string;
  bodyIndex?: number | null;
  pageStart?: number | null;
  pageEnd?: number | null;
}

export interface ReaderUnit {
  id: string;
  unit_id?: string;
  source_type?: "manual" | "periodical" | "classic_chapter";
  section?: string;
  title: string;
  displayTitle?: string;
  chapterTitle?: string;
  sourceName?: string;
  source_name?: string;
  category?: string;
  published_at?: string | null;
  publishedAt?: string | null;
  lang?: string;
  translator?: string;
  translatorModel?: string;
  content_status?: string;
  contentCached?: boolean;
  images_pending?: boolean;
  error_reason?: string;
  paragraphs?: string[];
  images?: ReaderImage[];
  sentences?: ReaderCue[];
  readAt?: number;
  completedAt?: number;
  bookId?: string;
  chapterIndex?: number;
  chapterSection?: "frontmatter" | "body" | "backmatter" | "hidden";
  bodyIndex?: number | null;
  pageStart?: number | null;
  pageEnd?: number | null;
  pageSource?: string;
  cover?: string;
  classicBook?: ReaderBook;
}

export interface ReaderHighlight {
  id: string;
  cueIndex: number;
  start: number;
  end: number;
  text?: string;
  color?: string;
  note?: string;
  createdAt?: number;
}

export interface ReaderChapter {
  chapterIndex: number;
  title: string;
  displayTitle?: string;
  customTitle?: string;
  articleId: string;
  section?: "frontmatter" | "body" | "backmatter" | "hidden";
  wordCount?: number;
  sentenceCount?: number;
  readAt?: number;
  completedAt?: number;
  bodyIndex?: number | null;
  pageStart?: number | null;
  pageEnd?: number | null;
  preview?: string;
}

export interface ReaderSummary {
  words?: number;
  sentences?: number;
  savedWords?: number;
  savedSentences?: number;
  highlights?: number;
  readSeconds?: number;
  recommendations?: Array<{ en: string; zh?: string; rank?: number; count?: number }>;
  [key: string]: unknown;
}

export interface ReaderPage {
  index: number;
  start: number;
  end: number;
  cues: ReaderCue[];
  paragraphIndexes: number[];
  images?: ReaderImage[];
}

export type ReaderMode = "scroll" | "paged";

export interface ReaderPreferences {
  bilingual: boolean;
  marks: boolean;
  paged: boolean;
  eyeCare: boolean;
  connectedSpeech: boolean;
  textSize: number;
  engine: "local" | "api";
}

export interface ReaderLesson {
  translation?: string;
  structure?: Array<{ segment: string; role: string }>;
  vocabulary?: Array<{
    word: string;
    lemma?: string;
    pos?: string;
    meaning?: string;
    phonetic?: string;
    tags?: string[];
    [key: string]: unknown;
  }>;
  expressions?: Array<{
    phrase: string;
    meaning?: string;
    explanation?: string;
    [key: string]: unknown;
  }>;
  tips?: string[];
  source?: string;
  cached?: boolean;
  [key: string]: unknown;
}
