import type { BankTask, Kind, Scale } from "./types";

export const KIND_LABEL: Record<Kind, string> = {
  cet6_essay: "六级作文",
  cet6_trans: "六级翻译",
  task2: "雅思 Task 2",
  task1: "雅思 Task 1 图表",
  letter: "雅思 G 类书信",
};

export const MINUTES: Record<Kind, number> = { cet6_essay: 30, cet6_trans: 30, task2: 40, task1: 20, letter: 20 };

const TYPES: Record<string, string> = {
  opinion: "观点论证", discussion: "讨论双方观点", advantages: "利弊", problem: "现象与对策", "two-part": "双问题",
  proverb: "名言哲理", letter: "应用书信", culture: "传统文化", society: "社会发展", tech: "科技生活", ecology: "生态环保",
  bar: "柱状图", line: "折线图", table: "表格",
};

export function taskType(task: BankTask) {
  const key = task.type || task.chart?.kind;
  return key ? TYPES[key] ?? key : "书信";
}

export function readWritingValue(key: string) {
  try { return localStorage.getItem(key) ?? ""; } catch { return ""; }
}

export function writeWritingValue(key: string, value: string) {
  try { localStorage.setItem(key, value); return true; } catch { return false; }
}

export const draftKey = (id: string, kind: Kind) => `essayDraft:${id || `own-${kind}`}`;
export const promptKey = (kind: Kind) => `essayPrompt:${kind}`;
export const wordCount = (text: string) => (text.match(/[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*/g) ?? []).length;
export const scoreScale = (kind: Kind, scale?: Scale) => scale ?? (kind === "cet6_essay" || kind === "cet6_trans" ? "cet15" : "ielts9");

export function score(value: number | null | undefined, scale: Scale) {
  if (value == null || !Number.isFinite(value)) return "–";
  return `${value.toFixed(1)}/${scale === "cet15" ? 15 : 9}`;
}
