import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { LessonContent, type Lesson } from "@/features/sentences/LessonContent";
import type { Note } from "@/features/dictionary/types";
import { api } from "@/lib/api";
import type { PlayerCue } from "./types";

function savedEngine() {
  try {
    const engine = localStorage.getItem("lessonEngine");
    if (engine === "local" || engine === "api") return engine;
  } catch { /* storage can be unavailable */ }
  return "";
}

export function PlayerLesson({ id, cue, track, revision, cache, saved, onReplay, onClose, onWord, onExpression, wordCard }: {
  id: string;
  cue: PlayerCue;
  track: string;
  revision: number;
  cache: Map<string, Lesson>;
  saved: Set<string>;
  onReplay: () => void;
  onClose: () => void;
  onWord: (note: Note, anchor: HTMLElement, result: Lesson) => void;
  onExpression: (phrase: string, explanation: string, result: Lesson) => void;
  wordCard: React.ReactNode;
}) {
  const [engine, setEngine] = useState(savedEngine);
  const [refresh, setRefresh] = useState(0);
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const previousRefresh = useRef(0);
  useEffect(() => {
    const key = (name: string) => JSON.stringify([cue.i, name, track, cue.text]);
    const force = previousRefresh.current !== refresh;
    previousRefresh.current = refresh;
    const cached = cache.get(key(engine));
    if (cached && !force) {
      setLesson({ ...cached, cached: true }); setError(""); setBusy(false);
      return;
    }
    const controller = new AbortController();
    setBusy(true); setError(""); setLesson(null);
    void api<Lesson>("/api/sentence/analyze", {
      method: "POST", signal: controller.signal, body: JSON.stringify({ videoId: id, index: cue.i,
        text: cue.text, engine: engine || undefined, force }),
    }).then(result => {
      if (controller.signal.aborted) return;
      const normalized = { ...result, structure: result.structure || [], vocabulary: result.vocabulary || [], expressions: result.expressions || [] };
      cache.set(key(engine), normalized);
      if (result.source) cache.set(key(result.source), normalized);
      setLesson(normalized);
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    }).finally(() => {
      if (!controller.signal.aborted) setBusy(false);
    });
    return () => controller.abort();
  }, [id, cue, engine, track, revision, refresh, cache]);

  return <Dialog open onOpenChange={open => { if (!open) onClose(); }}>
    <DialogContent className="player-dialog" showCloseButton={false} aria-describedby={undefined}
      onEscapeKeyDown={event => { if (wordCard) event.preventDefault(); }}>
      <header className="player-dialog-head">
        <Button size="sm" variant="outline" onClick={onReplay}>重播本句</Button>
        <DialogTitle>句子解析</DialogTitle>
        <DialogClose asChild><Button size="sm" variant="ghost">关闭</Button></DialogClose>
      </header>
      <div className="player-lesson-scroll">
        <p className="player-lesson-en" lang="en">{lesson?.sentence || cue.text}</p>
        {(lesson?.translation || cue.zh) && <p className="player-zh">{lesson?.translation || cue.zh}</p>}
        {busy && <p role="status">正在解析本句…</p>}
        {error && <p role="alert">{error}</p>}
        {lesson && <LessonContent lesson={lesson} saved={saved}
          onWord={(note, anchor) => onWord(note, anchor, lesson)}
          onToggleExpression={(phrase, explanation) => onExpression(phrase, explanation, lesson)} />}
      </div>
      {wordCard}
      <footer className="player-tools">
        <select aria-label="解析方式" value={engine || lesson?.source || ""} disabled={busy}
          onChange={event => {
            setEngine(event.target.value);
            try { localStorage.setItem("lessonEngine", event.target.value); } catch { /* optional preference */ }
          }}>
          <option value="" hidden>解析方式</option><option value="local">本地解析</option><option value="api">AI 精讲</option>
        </select>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => setRefresh(value => value + 1)}>重新解析</Button>
      </footer>
    </DialogContent>
  </Dialog>;
}
