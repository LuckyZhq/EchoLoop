import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { LookupResult, MdxEntry, Note, Profile, Source, VocabItem } from "./types";
import { savedSpans } from "./text";

const lookupCache = new Map<string, Note>();
const mdxCache = new Map<string, MdxEntry[]>();

function mdxKey(primary: string, lemma: string) {
  return `${primary.toLowerCase()}\0${lemma.toLowerCase()}`;
}

export function useDictionary({ live = false } = {}) {
  const [vocab, setVocab] = useState<VocabItem[]>([]);
  const [profile, setProfile] = useState<Profile>({});
  const [saving, setSaving] = useState<string[]>([]);
  const savingRef = useRef(new Set<string>());
  const loadRevision = useRef(0);

  const load = useCallback(async () => {
    const revision = ++loadRevision.current;
    const [items, nextProfile] = await Promise.all([
      api<VocabItem[]>("/api/vocab"),
      api<Profile>("/api/profile").catch(() => null),
    ]);
    if (revision !== loadRevision.current) return;
    setVocab(items);
    if (nextProfile) setProfile(nextProfile);
  }, []);

  useEffect(() => {
    const refresh = () => { void load().catch(() => {}); };
    refresh();
    const storage = (event: StorageEvent) => {
      if (event.key === "profileCache" || event.key === "echoloop:study-change") refresh();
    };
    window.addEventListener("profilechange", refresh);
    if (live) {
      window.addEventListener("focus", refresh);
      window.addEventListener("pageshow", refresh);
      window.addEventListener("storage", storage);
    }
    return () => {
      loadRevision.current++;
      window.removeEventListener("profilechange", refresh);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      window.removeEventListener("storage", storage);
    };
  }, [load, live]);

  // Only words in 单词复习 count as saved; a word merely marked 认识 is not.
  const learning = useMemo(
    () => new Map(vocab.filter(item => item.status === "learning").map(item => [item.en.toLowerCase(), item])),
    [vocab],
  );
  const saved = useMemo(() => new Set(learning.keys()), [learning]);

  const lookup = useCallback(async (word: string): Promise<Note> => {
    const key = word.toLowerCase();
    const cached = lookupCache.get(key);
    if (cached) return cached;
    const info = await api<LookupResult>(`/api/lookup?w=${encodeURIComponent(word)}&mdx=0`);
    const result: Note = {
      type: "word",
      lookup: true,
      surface: word,
      en: info.en || word,
      zh: info.zh || "",
      phonetic: info.phonetic || "",
      note: "",
      tags: info.tags || [],
      hasMdx: typeof info.hasMdx === "boolean" ? info.hasMdx : undefined,
      mdx: [],
    };
    lookupCache.set(key, result);
    if (typeof info.hasMdx === "boolean") setProfile(value => ({ ...value, hasMdx: info.hasMdx }));
    return result;
  }, []);

  const lookupMdx = useCallback(async (note: Note): Promise<MdxEntry[]> => {
    const primary = note.surface || note.en;
    const lemma = note.en || note.lemma || primary;
    const key = mdxKey(primary, lemma);
    const cached = mdxCache.get(key);
    if (cached) return cached;
    const info = await api<LookupResult>(
      `/api/lookup?w=${encodeURIComponent(primary)}&mdx=1&fallback=${encodeURIComponent(lemma)}`,
    );
    const entries = info.mdx || [];
    mdxCache.set(key, entries);
    if (typeof info.hasMdx === "boolean") setProfile(value => ({ ...value, hasMdx: info.hasMdx }));
    return entries;
  }, []);

  const toggleSaved = useCallback(async (
    note: Note,
    cue: { text: string; zh?: string; marks?: { key: string; s: number; e: number }[] },
    source: Source,
    wordIndex?: number,
  ) => {
    const key = note.type === "phrase" ? `p:${note.en}` : `w:${note.en}`;
    const lower = note.en.toLowerCase();
    if (savingRef.current.has(lower)) return null;
    savingRef.current.add(lower);
    setSaving(values => [...values, lower]);
    try {
      if (saved.has(lower)) {
        await api(`/api/vocab/${encodeURIComponent(lower)}`, { method: "DELETE" });
        loadRevision.current++;
        setVocab(values => values.filter(item => item.en.toLowerCase() !== lower));
        return false;
      }
      await api("/api/vocab", {
        method: "POST",
        body: JSON.stringify({
          ...note,
          key,
          sentence: cue.text,
          sentenceZh: cue.zh,
          spans: savedSpans({ i: 0, ...cue, notes: {} }, key, wordIndex),
          ...source,
        }),
      });
      loadRevision.current++;
      setVocab(values => {
        const previous = values.find(item => item.en.toLowerCase() === lower);
        return [{ ...note, key, status: "learning", srs: previous?.srs ?? null } as VocabItem, ...values.filter(item => item.en.toLowerCase() !== lower)];
      });
      return true;
    } finally {
      savingRef.current.delete(lower);
      setSaving(values => values.filter(value => value !== lower));
    }
  }, [saved]);

  const markKnown = useCallback(async (word: string) => {
    const next = await api<Profile>("/api/known", {
      method: "POST",
      body: JSON.stringify({ en: word, known: true }),
    });
    loadRevision.current++;
    setProfile(next);
    await load();
  }, [load]);

  return {
    vocab, profile, saved, learning, saving,
    hasMdx: profile.hasMdx ?? false,
    track: profile.track || "cet6",
    lookup, lookupMdx, toggleSaved, markKnown, reload: load,
  };
}
