import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { WORD_RE } from "@/features/dictionary/text";
import type { Mark, Note } from "@/features/dictionary/types";
import { ConnectedLine, type CSData, type Payload } from "@/features/knowledge/ConnectedLine";
import { fmtTime } from "@/lib/legacy";
import { CueTranslation, SentenceStar, SubtitleText } from "./PlayerSubtitles";
import type { PlayerCue, VideoData } from "./types";
import type { useVideoTranslation } from "./useVideoTranslation";

export function PlayerCaption({ cue, current, marks, learning, openWord, visible, empty, gloss, translated,
  speechEnabled, speech, dictating, saved, onSave, onMode, onSpeech }: {
  cue?: PlayerCue; current: number; marks: Mark[]; learning: Set<string>;
  openWord: (cue: PlayerCue, anchor: HTMLElement, word: string, index: number, note?: Note) => void;
  visible: boolean; empty: boolean; gloss: boolean; translated: boolean; speechEnabled: boolean;
  speech: { data?: CSData; payload: Payload | null; error?: string };
  dictating: boolean; saved: boolean; onSave: () => void; onMode: (show: boolean) => void; onSpeech: () => void;
}) {
  const words = cue && speech.data ? [...cue.text.matchAll(WORD_RE)] : [];
  return <div className="player-caption">
    <div className="player-tools" role="group" aria-label="当前句字幕显示">
      <Button size="xs" variant="outline" disabled={!cue} aria-pressed={!!cue && translated} onClick={() => onMode(true)}>本句双语</Button>
      <Button size="xs" variant="outline" disabled={!cue} aria-pressed={!!cue && !translated} onClick={() => onMode(false)}>本句英文</Button>
      <Button size="xs" variant="outline" disabled={!cue || dictating} aria-pressed={speechEnabled} onClick={onSpeech}>连读</Button>
      {visible && <SentenceStar saved={saved} onClick={onSave} />}
    </div>
    {cue && visible ? <div className="player-caption-text" data-spoken-cue={current}>
      {speech.data && speech.payload ? <ConnectedLine key={cue.i} data={speech.data} payload={speech.payload}
        onRule={rule => { location.hash = `#/knowledge?rule=${encodeURIComponent(rule.id)}`; }}
        wordProps={token => {
          const at = words.findIndex(match => match.index >= token.char_start && match.index < token.char_end);
          if (at < 0) return {};
          const match = words[at];
          const mark = marks.find(entry => entry.s <= match.index && entry.e >= match.index + match[0].length);
          const text = mark ? cue.text.slice(mark.s, mark.e) : match[0].replaceAll("’", "'");
          return { "data-k": at, tabIndex: 0, role: "button", className: mark ? "player-cs-mark" : "w",
            onClick: event => openWord(cue, event.currentTarget, text, at, mark ? cue.notes[mark.key] : undefined),
            onKeyDown: event => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                openWord(cue, event.currentTarget, text, at, mark ? cue.notes[mark.key] : undefined);
              }
            } };
        }} /> : <div lang="en"><SubtitleText cue={cue} marks={marks} learning={learning} openWord={openWord} gloss={gloss} /></div>}
      {translated && !gloss && <CueTranslation cue={cue} />}
      {speech.error && <p className="player-meta" role="status">{speech.error}</p>}
    </div> : <p className="player-meta">{empty ? "这个视频没有字幕。" : cue ? "听写中，字幕已隐藏" : "等待当前字幕"}</p>}
  </div>;
}

export function PlayerDialogs({ data, sourceOpen, onSource, translation, count }: {
  data: VideoData; sourceOpen: boolean; onSource: (open: boolean) => void;
  translation: ReturnType<typeof useVideoTranslation>; count: number;
}) {
  return <>
    <Dialog open={sourceOpen} onOpenChange={onSource}>
      <DialogContent className="player-dialog" showCloseButton={false} aria-describedby={undefined}>
        <DialogTitle>视频来源信息</DialogTitle>
        <dl className="player-source">
          {data.uploader && <><dt>来源</dt><dd>{data.uploader}</dd></>}
          {data.url && <><dt>原始链接</dt><dd>{/^https?:\/\//i.test(data.url) ? <a href={data.url} target="_blank" rel="noreferrer">{data.url}</a> : data.url}</dd></>}
          {!!data.duration && <><dt>时长</dt><dd>{fmtTime(data.duration)}</dd></>}
          {data.subtitleSource && <><dt>字幕来源</dt><dd>{data.subtitleSource === "whisper" ? "本机转写" : "平台字幕"}</dd></>}
        </dl>
        {!data.uploader && !data.url && !data.duration && !data.subtitleSource && <p>这个视频没有可显示的来源信息。</p>}
        <DialogClose asChild><Button size="sm" variant="outline">关闭</Button></DialogClose>
      </DialogContent>
    </Dialog>
    <Dialog open={Boolean(translation.prompt)} onOpenChange={open => { if (!open) translation.dismiss(); }}>
      <DialogContent className="player-dialog" showCloseButton={false}>
        <DialogTitle>重新翻译这个视频的 {count} 句字幕？</DialogTitle>
        <DialogDescription>{translation.prompt}</DialogDescription>
        <div className="player-tools">
          <DialogClose asChild><Button size="sm" variant="outline">取消</Button></DialogClose>
          <Button size="sm" onClick={() => void translation.start()}>重新翻译</Button>
        </div>
      </DialogContent>
    </Dialog>
  </>;
}
