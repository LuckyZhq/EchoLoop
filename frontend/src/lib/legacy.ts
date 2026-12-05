import { api } from "@/lib/api";
import { readPref } from "@/lib/preferences";

const POS_GROUPS: Record<string, string> = {
  n: "n", pl: "n", v: "v", vt: "v", vi: "v", aux: "v", modal: "v", "link-v": "v",
  a: "adj", adj: "adj", ad: "adv", adv: "adv", prep: "prep", conj: "conj",
  pron: "pron", art: "pron", det: "pron", num: "other", int: "other", abbr: "other",
};
const POS_TOKEN = "(?:link-v|modal|pron|prep|conj|abbr|adv|adj|aux|art|num|int|det|vt|vi|pl|ad|n|v|a)\\.";
const POS_SPLIT = new RegExp(`(?:\\s+|[;；]\\s*)(?=${POS_TOKEN}(?:\\s|$))`, "gi");
const POS_LINE = new RegExp(`^(${POS_TOKEN})\\s*(.*)$`, "i");

export function escapeHtml(value: unknown) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]!));
}

function cleanMeaningBody(value: string) {
  const text = value.trim().replace(/[;；\s]+$/g, "");
  if (!text) return "";
  return /[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(text)
    ? text.replace(/\s*[;；]+\s*/g, "；").replace(/^；+|；+$/g, "")
    : text.replace(/\s*;\s*/g, "; ");
}

export function formatMeaningHtml(value: unknown) {
  const raw = String(value ?? "").trim();
  if (!raw) return "";
  const segments = raw.split(/\r?\n/).flatMap(line => line.split(POS_SPLIT)).map(part => part.trim()).filter(Boolean);
  let hasPos = false;
  const rows = segments.map(segment => {
    const match = POS_LINE.exec(segment);
    if (!match) return { pos: "", body: cleanMeaningBody(segment) || segment };
    hasPos = true;
    return { pos: match[1], body: cleanMeaningBody(match[2]) };
  });
  if (!hasPos) return `<div class="meaning-plain">${rows.map(row => escapeHtml(row.body)).join("<br>")}</div>`;
  return `<div class="meaning-list">${rows.map(row => row.pos
    ? `<div class="meaning-row"><span class="pos-tag" data-pos="${POS_GROUPS[row.pos.toLowerCase().replace(/\.+$/, "")] || "other"}">${escapeHtml(row.pos)}</span>${row.body ? `<span class="meaning-text">${escapeHtml(row.body)}</span>` : ""}</div>`
    : `<div class="meaning-plain">${escapeHtml(row.body)}</div>`).join("")}</div>`;
}

export function fmtTime(value: number) {
  const total = Math.max(0, Math.floor(value || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
    : `${minutes}:${String(seconds).padStart(2, "0")}`;
}

const NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
  "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"];
const CONTRACTIONS: [RegExp, string][] = [
  [/^can't$/, "can not"], [/^cannot$/, "can not"], [/^won't$/, "will not"], [/^shan't$/, "shall not"],
  [/^(\w+)n't$/, "$1 not"], [/^(\w+)'m$/, "$1 am"], [/^(\w+)'re$/, "$1 are"], [/^(\w+)'ve$/, "$1 have"],
  [/^(\w+)'ll$/, "$1 will"], [/^(\w+)'d$/, "$1 would"], [/^(\w+)'s$/, "$1 is"],
];

function dictTokens(text: string) {
  return text.replace(/[’‘`]/g, "'").match(/[A-Za-z0-9]+(?:'[A-Za-z]+)*/g) || [];
}
function spelling(word: string) {
  if (word.length <= 4) return word;
  return word.replace(/our(s?)$/, "or$1").replace(/is(e|ed|es|ing|ation|ations)$/, "iz$1")
    .replace(/ys(e|ed|es|ing)$/, "yz$1").replace(/tre(s?)$/, "ter$1");
}
function normalizeWord(word: string) {
  let value = word.toLowerCase();
  const number = NUM_WORDS.indexOf(value);
  if (number >= 0) return [String(number)];
  if (value === "ok") value = "okay";
  for (const [pattern, full] of CONTRACTIONS) if (pattern.test(value)) return value.replace(pattern, full).split(" ").map(spelling);
  return [spelling(value)];
}
function flatten(words: string[]) {
  return words.flatMap((word, owner) => normalizeWord(word).map(norm => ({ norm, owner })));
}
function editDistance(left: string, right: string) {
  let previous = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let row = 1; row <= left.length; row++) {
    const current = [row];
    for (let column = 1; column <= right.length; column++) {
      current[column] = Math.min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + (left[row - 1] === right[column - 1] ? 0 : 1));
    }
    previous = current;
  }
  return previous[right.length];
}
function lcsPairs(left: string[], right: string[]) {
  const rows = left.length, columns = right.length;
  const dp = Array.from({ length: rows + 1 }, () => new Uint16Array(columns + 1));
  for (let i = rows - 1; i >= 0; i--) {
    for (let j = columns - 1; j >= 0; j--) {
      dp[i][j] = left[i] === right[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const pairs: [number, number][] = [];
  for (let i = 0, j = 0; i < rows && j < columns;) {
    if (left[i] === right[j]) { pairs.push([i, j]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) i++;
    else j++;
  }
  return pairs;
}

export interface DictationResult {
  score: number;
  words: { text: string; s: "ok" | "spell" | "wrong" | "miss"; typed: string }[];
  extras: string[];
}

export const DICT_PASS = 0.9;

export function dictationVerdict(score: number) {
  const pct = Math.round(score * 100);
  if (pct === 100) return "全对";
  if (pct >= 90) return "很好，看看小错";
  if (pct >= 60) return "对照红色部分，再听一遍";
  return "建议慢速重听几遍";
}

export function gradeDictation(answer: string, typed: string): DictationResult {
  const words = dictTokens(answer), typedWords = dictTokens(typed);
  const left = flatten(words), right = flatten(typedWords);
  const status: { s: "ok" | "spell" | "wrong" | "miss"; typed: string | null }[] = left.map(() => ({ s: "miss", typed: null }));
  const extras: string[] = [];
  let previousLeft = -1, previousRight = -1;
  for (const [nextLeft, nextRight] of [...lcsPairs(left.map(item => item.norm), right.map(item => item.norm)), [left.length, right.length] as [number, number]]) {
    const gapLeft: number[] = [], gapRight: number[] = [];
    for (let i = previousLeft + 1; i < nextLeft; i++) gapLeft.push(i);
    for (let j = previousRight + 1; j < nextRight; j++) gapRight.push(j);
    gapLeft.forEach((leftIndex, index) => {
      const rightIndex = gapRight[index];
      if (rightIndex === undefined) return;
      const close = editDistance(left[leftIndex].norm, right[rightIndex].norm) <= Math.max(1, Math.floor(left[leftIndex].norm.length / 4));
      status[leftIndex] = { s: close ? "spell" : "wrong", typed: typedWords[right[rightIndex].owner] };
    });
    gapRight.slice(gapLeft.length).forEach(index => extras.push(typedWords[right[index].owner]));
    if (nextLeft < left.length) status[nextLeft] = { s: "ok", typed: typedWords[right[nextRight].owner] };
    previousLeft = nextLeft;
    previousRight = nextRight;
  }
  const ok = status.filter(item => item.s === "ok").length, spell = status.filter(item => item.s === "spell").length;
  const score = left.length ? Math.round((ok + spell * 0.5) / (left.length + extras.length * 0.5) * 1000) / 1000 : 1;
  const display = words.map((text, owner) => {
    const parts = status.filter((_, index) => left[index].owner === owner);
    const kinds = new Set(parts.map(part => part.s));
    const state: "ok" | "spell" | "wrong" = kinds.size === 1
      ? ([...kinds][0] as "ok" | "spell" | "wrong" | "miss") === "miss" ? "wrong" : [...kinds][0] as "ok" | "spell" | "wrong"
      : [...kinds].every(kind => kind === "ok" || kind === "spell") ? "spell" : "wrong";
    return { text, s: state, typed: [...new Set(parts.map(part => part.typed).filter(Boolean))].join(" ") };
  });
  return { score, words: display, extras: [...new Set(extras)] };
}

let ttsAudio: HTMLAudioElement | null = null;
let ttsState: { status?: string } | null = null;
let ttsCheckedAt = 0;
const neuralAccents = new Set(["uk", "uk-male", "us"]);

function systemSpeak(text: string, rate: number) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  const accent = readPref("voice");
  const language = accent === "us" ? "en-US" : accent === "au" ? "en-AU" : "en-GB";
  const voices = speechSynthesis.getVoices().filter(voice => voice.lang.replace("_", "-").startsWith("en"));
  const voice = voices.find(item => item.lang.replace("_", "-") === language && /Premium|Enhanced|Neural|Natural|Google/i.test(item.name))
    || voices.find(item => item.lang.replace("_", "-") === language)
    || voices[0];
  if (voice) utterance.voice = voice;
  utterance.lang = voice?.lang || language;
  utterance.rate = rate;
  speechSynthesis.speak(utterance);
}

export async function speak(text: string, rate = 0.95) {
  if (!text) return;
  speechSynthesis?.cancel();
  ttsAudio?.pause();
  if (readPref("ttsEngine") !== "neural" || !neuralAccents.has(readPref("voice"))) return systemSpeak(text, rate);
  if (!ttsState || (ttsState.status !== "ready" && Date.now() - ttsCheckedAt >= 10000)) {
    ttsCheckedAt = Date.now();
    ttsState = await api<{ status?: string }>("/api/tts/status").catch(() => ({ status: "error" }));
  }
  if (ttsState.status !== "ready") {
    if (ttsState.status === "missing") {
      ttsState = { status: "downloading" };
      void api("/api/tts/download", { method: "POST" }).catch(() => undefined);
    }
    return systemSpeak(text, rate);
  }
  ttsAudio ||= new Audio();
  const params = new URLSearchParams({ text, accent: readPref("voice"), speed: String(Math.round(rate * 100) / 100) });
  ttsAudio.src = `/api/tts?${params}`;
  try { await ttsAudio.play(); } catch { systemSpeak(text, rate); }
}

export function downloadCsv(filename: string, rows: unknown[][]) {
  const quote = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  const blob = new Blob(["\ufeff" + rows.map(row => row.map(quote).join(",")).join("\n")], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}
