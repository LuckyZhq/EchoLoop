export type NoteType = "word" | "phrase";

export interface MdxEntry {
  dictionaryId?: string;
  dictionaryName?: string;
  keyText?: string;
  html: string;
}

export interface Note {
  type: NoteType;
  en: string;
  zh?: string;
  phonetic?: string;
  tags?: string[];
  note?: string;
  pos?: string;
  lemma?: string;
  lookup?: boolean;
  surface?: string;
  hasMdx?: boolean;
  mdx?: MdxEntry[];
}

export interface LookupResult {
  type?: NoteType;
  en?: string;
  zh?: string;
  phonetic?: string;
  tags?: string[];
  note?: string;
  hasMdx?: boolean;
  mdx?: MdxEntry[];
}

export interface Mark {
  key: string;
  s: number;
  e: number;
}

export interface Cue {
  i: number;
  text: string;
  zh?: string;
  marks?: Mark[];
  notes?: Record<string, Note>;
}

export interface Source {
  videoId?: string;
  time?: number;
  articleId?: string;
  sentenceIndex?: number;
}

export interface VocabItem extends Note {
  key?: string;
  status?: string;
  srs?: { due?: number; ivl?: number; reps?: number };
}

export interface Profile {
  track?: string;
  hasMdx?: boolean;
  markRange?: { lo: number; hi: number; perCue: number };
  known?: string[];
  mature?: string[];
}
