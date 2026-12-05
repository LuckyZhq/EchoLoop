import { useCallback, useState } from "react";
import { readPref, writePref } from "@/lib/preferences";
import type { ReaderPreferences } from "./types";

function flag(key: string, fallback = false) {
  try {
    const value = localStorage.getItem(key);
    return value === null ? fallback : value === "1";
  } catch {
    return fallback;
  }
}

function marksFlag() {
  try {
    const stored = localStorage.getItem("readingMarks");
    if (stored === "1") return true;
    if (stored === "0") return false;
  } catch {
    /* fall through to the shared preference */
  }
  return readPref("marks") === "1";
}

function initial(): ReaderPreferences {
  return {
    bilingual: flag("readingZh"),
    marks: marksFlag(),
    paged: flag("readingPaged", true),
    eyeCare: flag("readingEyeCare"),
    connectedSpeech: flag("articleConnectedSpeech"),
    textSize: Number(readPref("textSize")) || 1,
    engine: (() => {
      try { return localStorage.getItem("readerLessonEngine") === "api" ? "api" : "local"; } catch { return "local"; }
    })(),
  };
}

export function useReaderPreferences() {
  const [preferences, setPreferences] = useState<ReaderPreferences>(initial);
  const update = useCallback((patch: Partial<ReaderPreferences>) => {
    setPreferences(value => {
      const next = { ...value, ...patch };
      try {
        localStorage.setItem("readingZh", next.bilingual ? "1" : "0");
        localStorage.setItem("readingMarks", next.marks ? "1" : "0");
        localStorage.setItem("readingPaged", next.paged ? "1" : "0");
        localStorage.setItem("readingEyeCare", next.eyeCare ? "1" : "0");
        localStorage.setItem("articleConnectedSpeech", next.connectedSpeech ? "1" : "0");
        localStorage.setItem("readerLessonEngine", next.engine);
        writePref("textSize", String(next.textSize));
      } catch {
        /* preferences are best-effort */
      }
      return next;
    });
  }, []);
  return { preferences, update };
}
