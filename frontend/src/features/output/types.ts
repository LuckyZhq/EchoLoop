export interface Targets {
  words: { en: string; zh?: string }[];
  sentences: { text: string; zh?: string }[];
}

export interface TargetOutcomeData {
  usedTargetWords?: { word: string; matched: string }[];
  missedTargetWords?: string[];
}
