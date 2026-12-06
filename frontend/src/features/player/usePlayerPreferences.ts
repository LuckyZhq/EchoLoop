import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { choices, readPref, writePref, type PrefKey } from "@/lib/preferences";

const keys = ["speed", "loop", "autoPause", "zh", "marks", "karaoke", "gloss", "follow", "textSize",
  "readingFont", "nowColor", "csAccent", "csStyle", "csDisplay", "playerConnectedSpeech"] as const;
type Key = typeof keys[number];

function read(): Record<Key, string> {
  const prefs = Object.fromEntries(keys.filter(key => key !== "playerConnectedSpeech").map(key => [key, readPref(key)]));
  let speech = "0";
  try { speech = localStorage.getItem("playerConnectedSpeech") === "1" ? "1" : "0"; } catch { /* optional preference */ }
  return { ...prefs, playerConnectedSpeech: speech } as Record<Key, string>;
}

export function usePlayerPreferences() {
  const [prefs, setPrefs] = useState(read);
  useEffect(() => {
    const sync = () => setPrefs(previous => {
      const next = read();
      return keys.every(key => next[key] === previous[key]) ? previous : next;
    });
    const storage = (event: StorageEvent) => { if (event.key === null || keys.includes(event.key as Key)) sync(); };
    window.addEventListener("storage", storage);
    window.addEventListener("echoloop-preference", sync);
    window.addEventListener("pageshow", sync);
    return () => {
      window.removeEventListener("storage", storage);
      window.removeEventListener("echoloop-preference", sync);
      window.removeEventListener("pageshow", sync);
    };
  }, []);

  useEffect(() => {
    if (prefs.playerConnectedSpeech !== "1") return;
    const fields = ["csAccent", "csStyle", "csDisplay"] as const;
    try { if (fields.every(field => localStorage.getItem(field) !== null)) return; }
    catch { return; }
    const controller = new AbortController();
    void api<Partial<Record<typeof fields[number], string>>>("/api/settings", { signal: controller.signal }).then(settings => {
      if (controller.signal.aborted) return;
      for (const field of fields) {
        const value = settings[field];
        if (value && localStorage.getItem(field) === null && choices[field].some(([allowed]) => allowed === value)) writePref(field, value);
      }
      window.dispatchEvent(new Event("echoloop-preference"));
    }).catch(() => {});
    return () => controller.abort();
  }, [prefs.playerConnectedSpeech]);

  function update(values: Partial<Record<Key, string>>) {
    try {
      for (const [key, value] of Object.entries(values)) {
        if (key === "playerConnectedSpeech") localStorage.setItem(key, value);
        else writePref(key as PrefKey, value);
      }
    } catch { /* session still accepts changes without storage */ }
    setPrefs(previous => ({ ...previous, ...values }));
  }
  return [prefs, update] as const;
}
