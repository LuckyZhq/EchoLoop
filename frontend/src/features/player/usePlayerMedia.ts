import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import { indexAt, wordStarts } from "./timeline";
import type { PlayerCue } from "./types";

interface Modes {
  speed: number;
  loop: boolean;
  autoPause: boolean;
  dictate: boolean;
  lesson: boolean;
  karaoke: boolean;
}

interface Controls {
  seek: (time: number, index?: number) => void;
  sentence: (index: number, play?: boolean, rate?: number) => void;
  play: () => void;
  pause: () => void;
  sync: () => void;
}

const recentWrites = new Map<string, Promise<unknown>>();
const SESSION = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
const sequences = new Map<string, number>();

function nextSequence(id: string) {
  const value = (sequences.get(id) ?? 0) + 1;
  sequences.set(id, value);
  return value;
}

export function pendingProgress(id: string) {
  return recentWrites.get(id);
}

function beacon(path: string, body: object) {
  return navigator.sendBeacon?.(path, new Blob([JSON.stringify(body)], { type: "application/json" })) ?? false;
}

function postActivity(seconds: number, leaving: boolean) {
  const body = { kind: "listen", seconds };
  if (leaving && beacon("/api/activity", body)) return;
  void fetch("/api/activity", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: leaving }).catch(() => {});
}

export function usePlayerMedia({
  video, workspace, id, source, cues, initialTime, modes, notice,
}: {
  video: RefObject<HTMLVideoElement | null>;
  workspace: RefObject<HTMLDivElement | null>;
  id: string;
  source: string;
  cues: PlayerCue[];
  initialTime: number;
  modes: Modes;
  notice: (message: string) => void;
}) {
  const controls = useRef<Controls | null>(null);
  const options = useRef({ cues, modes, notice });
  const previousSpeed = useRef<number | undefined>(undefined);
  const [current, setCurrent] = useState(-1);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState(false);

  useLayoutEffect(() => {
    options.current = { cues, modes, notice };
    const media = video.current;
    if (media && (!modes.dictate || previousSpeed.current !== modes.speed)) {
      media.defaultPlaybackRate = modes.speed;
      if (media.playbackRate !== modes.speed) media.playbackRate = modes.speed;
    }
    previousSpeed.current = modes.speed;
    controls.current?.sync();
  });

  useLayoutEffect(() => {
    const media = video.current;
    if (!media) return;
    let active = true;
    let index = -1;
    let stopped = -1;
    let queued: { time: number; index?: number } | null = { time: initialTime };
    let restoring = true;
    let changed = false;
    let playingEvent = false;
    let frame = 0;
    let lastSave = performance.now();
    let savedTime: number | undefined;
    let since: number | null = null;
    let listening = 0;
    let starts: number[] = [];
    let timeline: PlayerCue[] | null = null;
    let words: number[] = [];
    let timedCue: PlayerCue | undefined;
    let lit: HTMLElement[] = [];
    let litIndex = -2;
    let litWord = -2;

    const syncTimeline = () => {
      if (timeline !== options.current.cues) {
        timeline = options.current.cues;
        starts = timeline.map(cue => cue.start);
      }
    };
    const select = (next: number) => {
      if (next === index) return;
      index = next;
      setCurrent(next);
    };
    const highlight = (force = false) => {
      const cue = options.current.cues[index];
      if (cue !== timedCue) {
        timedCue = cue;
        words = cue ? wordStarts(cue) : [];
      }
      const t = media.currentTime;
      const word = cue && options.current.modes.karaoke && !options.current.modes.dictate &&
        t >= cue.start - 0.05 && t < cue.end + 0.3 ? indexAt(words, t, 0.03) : -1;
      if (!force && litIndex === index && litWord === word) return;
      for (const node of lit) node.classList.remove("is-spoken");
      lit = [];
      litIndex = index;
      litWord = word;
      if (word < 0) return;
      const caption = workspace.current?.querySelector(`[data-spoken-cue="${index}"]`);
      const row = document.getElementById(`player-cue-${cue!.i}`);
      for (const root of [caption, row]) {
        const node = root?.querySelector<HTMLElement>(`[data-k="${word}"]`);
        if (!node) continue;
        lit.push(node);
        const gloss = node.closest<HTMLElement>(".player-gloss");
        if (gloss) lit.push(gloss);
      }
      for (const node of lit) node.classList.add("is-spoken");
    };

    const persist = (leaving = false) => {
      if (restoring || !changed || !Number.isFinite(media.currentTime)) return;
      lastSave = performance.now();
      const time = Math.round(media.currentTime * 10) / 10;
      if (time === savedTime) return;
      savedTime = time;
      const body = { videoId: id, time, clientSession: SESSION, clientSeq: nextSequence(id) };
      const previous = recentWrites.get(id);
      const send = () => {
        if (leaving && beacon("/api/recent", body)) return;
        return fetch("/api/recent", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: leaving })
          .then(response => { if (!response.ok) throw new Error(String(response.status)); });
      };
      const task = (previous ? previous.then(send) : Promise.resolve(send()))
        .catch(() => { if (savedTime === time) savedTime = undefined; })
        .finally(() => { if (recentWrites.get(id) === task) recentWrites.delete(id); });
      recentWrites.set(id, task);
    };

    const meter = (running: boolean, leaving = false) => {
      const now = performance.now();
      if (since !== null) listening += (now - since) / 1000;
      since = running ? now : null;
      if (listening >= 5 || (leaving && listening >= 1)) {
        postActivity(listening, leaving);
        listening = 0;
      }
    };
    const audible = () => playingEvent && !media.paused && !media.seeking && !media.ended && !document.hidden;
    const seek = (time: number, next?: number) => {
      stopped = -1;
      syncTimeline();
      if (media.readyState < 1) {
        queued = { time, index: next };
        select(next ?? indexAt(starts, time, 0.05));
        return;
      }
      queued = null;
      const target = Math.max(0, Math.min(Number.isFinite(media.duration) ? media.duration : time, time));
      select(next ?? indexAt(starts, target, 0.05));
      if (Math.abs(target - media.currentTime) > 0.0001) {
        meter(false);
        media.currentTime = target;
      } else {
        restoring = false;
      }
      highlight();
    };
    const play = () => {
      void media.play().catch(error => {
        if (active && error.name !== "AbortError") options.current.notice("无法开始播放，请使用视频播放按钮重试。");
      });
    };
    const sentence = (next: number, start = true, rate?: number) => {
      const list = options.current.cues;
      if (!list.length) return;
      next = Math.max(0, Math.min(list.length - 1, next));
      const cue = list[next];
      changed = true;
      seek(cue.start + Math.min(0.01, Math.max(0, (cue.end - cue.start) / 2)), next);
      if (rate !== undefined) media.playbackRate = rate;
      if (start) play();
    };
    const tick = () => {
      if (media.seeking || restoring) return;
      const { modes: flags, cues: list } = options.current;
      const cue = list[index];
      const time = media.currentTime;
      if (!media.paused && !media.ended && cue && stopped < 0) {
        if ((flags.dictate || flags.lesson || flags.autoPause) && time >= cue.end) {
          stopped = index;
          media.pause();
          highlight();
          return;
        }
        if (flags.loop && !flags.dictate && !flags.lesson && !flags.autoPause &&
            time >= cue.end - Math.min(0.025, Math.max(0, (cue.end - cue.start) / 4))) {
          sentence(index, false);
          return;
        }
      }
      if (stopped < 0 && !(cue && (flags.dictate || flags.lesson))) {
        syncTimeline();
        select(indexAt(starts, time, flags.loop || flags.autoPause ? 0 : 0.05));
      }
      highlight();
    };
    const onFrame = () => {
      frame = 0;
      tick();
      if (playingEvent && !media.paused && !media.ended) frame = requestAnimationFrame(onFrame);
    };
    const metadata = () => {
      if (!queued) return;
      const next = queued;
      seek(next.time, next.index);
    };
    const onSeek = () => {
      stopped = -1;
      if (!restoring) changed = true;
      meter(false);
      highlight();
    };
    const onSeeked = () => {
      if (media.seeking) return;
      const initial = restoring;
      restoring = false;
      if (!initial) changed = true;
      syncTimeline();
      const cue = options.current.cues[index];
      if (!cue || media.currentTime < cue.start - 0.05 || media.currentTime >= cue.end) {
        stopped = -1;
        select(indexAt(starts, media.currentTime, 0.05));
      }
      meter(audible());
      tick();
      if (!initial && media.paused) persist();
    };
    const onPlay = () => {
      if (media.paused) return;
      if (stopped >= 0) {
        const previous = stopped;
        const { modes: flags, cues: list } = options.current;
        stopped = -1;
        if (flags.dictate || flags.lesson) sentence(previous, false);
        else if (flags.autoPause && list[previous + 1]) sentence(previous + 1, false);
      }
      changed = true;
      setPlaying(true);
    };
    const onPlaying = () => {
      if (media.paused) return;
      playingEvent = true;
      setPlaying(true);
      if (!frame) frame = requestAnimationFrame(onFrame);
      meter(audible());
    };
    const suspend = () => {
      playingEvent = false;
      meter(false);
    };
    const onPause = () => {
      if (!media.paused && !media.ended) return;
      suspend();
      setPlaying(false);
      cancelAnimationFrame(frame);
      frame = 0;
      persist();
    };
    const onEnded = () => {
      onPause();
      const { modes: flags, cues: list } = options.current;
      if (flags.loop && !flags.autoPause && !flags.dictate && !flags.lesson &&
          list[index] && list[index].end >= media.duration - 0.05) sentence(index);
    };
    const onTime = () => {
      tick();
      if (!media.paused && performance.now() - lastSave >= 15000) persist();
    };
    const onError = () => {
      suspend();
      setPlaying(false);
      setError(true);
    };
    const leave = () => {
      meter(false, true);
      persist(true);
    };
    const visibility = () => meter(audible());
    const listeners = {
      loadedmetadata: metadata, seeking: onSeek, seeked: onSeeked,
      play: onPlay, playing: onPlaying, pause: onPause, ended: onEnded,
      waiting: suspend, timeupdate: onTime, error: onError,
    };
    for (const [name, handler] of Object.entries(listeners)) media.addEventListener(name, handler);
    window.addEventListener("pagehide", leave);
    window.addEventListener("pageshow", visibility);
    document.addEventListener("visibilitychange", visibility);
    const interval = window.setInterval(() => meter(audible()), 30000);

    controls.current = {
      seek: (time, next) => { changed = true; seek(time, next); },
      sentence, play,
      pause: () => media.pause(),
      sync: () => highlight(true),
    };
    syncTimeline();
    select(indexAt(starts, initialTime, 0.05));
    setError(false);
    if (source) media.src = source;

    return () => {
      active = false;
      controls.current = null;
      for (const [name, handler] of Object.entries(listeners)) media.removeEventListener(name, handler);
      window.removeEventListener("pagehide", leave);
      window.removeEventListener("pageshow", visibility);
      document.removeEventListener("visibilitychange", visibility);
      window.clearInterval(interval);
      cancelAnimationFrame(frame);
      meter(false, true);
      persist();
      media.pause();
      media.removeAttribute("src");
      media.load();
    };
  }, [video, workspace, id, source, initialTime]);

  return { current, playing, error, controls };
}
