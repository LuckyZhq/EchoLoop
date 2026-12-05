import { useCallback, useEffect, useRef, useState } from "react";
import { readPref } from "@/lib/preferences";
import type { ReaderCue } from "./types";

const neuralAccents = new Set(["uk", "uk-male", "us"]);

function releaseAudio(player: HTMLAudioElement | null) {
  if (!player) return;
  player.onended = null;
  player.onerror = null;
  try { player.pause(); } catch { /* already detached */ }
  try {
    player.removeAttribute("src");
    player.load();
  } catch {
    /* audio element may no longer be usable */
  }
}

function fallbackVoice(text: string, rate: number, onEnd: () => void) {
  if (!("speechSynthesis" in window)) return false;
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
  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    onEnd();
  };
  utterance.onend = finish;
  utterance.onerror = finish;
  speechSynthesis.speak(utterance);
  return true;
}

export function useReaderSpeech(cues: ReaderCue[], onSentence: (index: number) => void) {
  const [speaking, setSpeaking] = useState(false);
  const [current, setCurrent] = useState<number | null>(null);
  const run = useRef(0);
  const audio = useRef<HTMLAudioElement | null>(null);

  const stop = useCallback(() => {
    run.current += 1;
    releaseAudio(audio.current);
    audio.current = null;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    setSpeaking(false);
    setCurrent(null);
  }, []);

  useEffect(() => () => stop(), [stop]);

  const play = useCallback((index: number) => {
    const cue = cues[index];
    if (!cue) { setSpeaking(false); setCurrent(null); return; }
    const token = run.current;
    setCurrent(index);
    onSentence(index);
    const next = () => {
      if (token !== run.current) return;
      if (index + 1 >= cues.length) {
        setSpeaking(false);
        setCurrent(null);
        return;
      }
      play(index + 1);
    };
    const neural = readPref("ttsEngine") === "neural" && neuralAccents.has(readPref("voice"));
    if (!neural) {
      if (!fallbackVoice(cue.text, 0.95, next)) {
        setSpeaking(false);
        setCurrent(null);
      }
      return;
    }
    releaseAudio(audio.current);
    const player = new Audio(`/api/tts?${new URLSearchParams({ text: cue.text, accent: readPref("voice"), speed: "0.95" })}`);
    audio.current = player;
    let fellBack = false;
    const fail = () => {
      if (token !== run.current || fellBack) return;
      fellBack = true;
      if (audio.current === player) audio.current = null;
      releaseAudio(player);
      if (!fallbackVoice(cue.text, 0.95, next)) {
        setSpeaking(false);
        setCurrent(null);
      }
    };
    player.onended = () => {
      if (token !== run.current) return;
      if (audio.current === player) audio.current = null;
      releaseAudio(player);
      next();
    };
    player.onerror = fail;
    void player.play().catch(fail);
  }, [cues, onSentence]);

  const start = useCallback((index = 0) => {
    stop();
    setSpeaking(true);
    run.current += 1;
    play(index);
  }, [play, stop]);

  const speakOne = useCallback((index: number) => {
    stop();
    const token = run.current;
    const cue = cues[index];
    if (!cue) return;
    if (readPref("ttsEngine") === "neural" && neuralAccents.has(readPref("voice"))) {
      const player = new Audio(`/api/tts?${new URLSearchParams({ text: cue.text, accent: readPref("voice"), speed: "0.95" })}`);
      audio.current = player;
      let fellBack = false;
      const fail = () => {
        if (token !== run.current || fellBack) return;
        fellBack = true;
        if (audio.current === player) audio.current = null;
        releaseAudio(player);
        fallbackVoice(cue.text, 0.95, () => {});
      };
      player.onended = () => {
        if (token !== run.current) return;
        if (audio.current === player) audio.current = null;
        releaseAudio(player);
      };
      player.onerror = fail;
      void player.play().catch(fail);
    } else {
      fallbackVoice(cue.text, 0.95, () => {});
    }
  }, [cues, stop]);

  return { speaking, current, start, stop, speakOne };
}
