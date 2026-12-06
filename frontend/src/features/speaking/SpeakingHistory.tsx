import { useLayoutEffect, useRef, useState } from "react";
import { EmptyState } from "@/components/ui/page";
import { legacyUrl } from "@/lib/api";
import { band, DeliveryStats, SpeakingFeedback } from "./SpeakingFeedback";
import { useSpeakingAudio } from "./useSpeakingAudio";
import type { SpeakingInfo, TestEntry } from "./types";

function HistoryDetail({ entry, active }: { entry: TestEntry; active: boolean }) {
  const historical = useRef<HTMLAudioElement>(null);
  const audio = useSpeakingAudio();
  const [error, setError] = useState("");
  const path = entry.rec ? legacyUrl(`/api/speaking/rec/${encodeURIComponent(entry.rec)}`) : undefined;
  const { stop } = audio;

  useLayoutEffect(() => {
    if (!active) { stop(); return; }
    const player = historical.current;
    if (!player || !path) return;
    player.src = path;
    const pause = () => player.pause();
    window.addEventListener("pagehide", pause);
    return () => {
      window.removeEventListener("pagehide", pause);
      player.pause();
      player.removeAttribute("src");
      player.load();
    };
  }, [active, path, stop]);

  return <article className="speaking-sheet speaking-history-detail">
    <h3>Part {entry.part} · <span lang="en">{entry.question}</span></h3>
    {path && <audio ref={historical} controls preload="none" aria-label="历史录音"
      onPlay={stop} onError={() => setError("这条历史录音无法播放。")} />}
    {(error || audio.error) && <p role="alert">{error || audio.error}</p>}
    <p className="speaking-transcript" lang="en">{entry.transcript}</p>
    {entry.stats?.wpm != null && <DeliveryStats data={entry.stats} />}
    <SpeakingFeedback entry={entry} onSample={text => { historical.current?.pause(); void audio.speak(text); }} />
  </article>;
}

export function SpeakingHistory({ info, active }: { info: SpeakingInfo; active: boolean }) {
  const [selected, setSelected] = useState<string | null>(null);
  const keyOf = (entry: TestEntry, index: number) => entry.id || entry.rec || `${entry.at}:${index}`;
  const entry = info.tests.find((item, index) => keyOf(item, index) === selected);
  const items = [
    [info.shadowCount, "跟读过的句子"],
    [info.shadowAverage == null ? "–" : `${Math.round(info.shadowAverage * 100)}%`, "最近 50 句平均"],
    [info.tests.length, "评过分的模考回答"],
  ];
  return <>
    <dl className="speaking-stats">{items.map(([value, title]) => <div key={title}><dt>{title}</dt><dd>{value}</dd></div>)}</dl>
    <h2>模考记录{info.tests.length > 0 && <small className="speaking-meta"> · {info.tests.length} 次</small>}</h2>
    {!info.tests.length ? <EmptyState title="还没有模考评分记录" detail="在「口语模考」里答一题，再点击 AI 评分。" /> :
      <ul className="speaking-history">
        {info.tests.map((item, index) => {
          const key = keyOf(item, index);
          const scale = item.result?.scale ?? (item.mode === "cet6" ? "cet15" : "ielts9");
          return <li key={key}><button type="button" aria-pressed={key === selected} onClick={() => setSelected(key)}>
            <strong>{band(item.result?.overall, scale, item.result?.grade)}</strong>
            <span><small className="speaking-meta">{item.mode === "cet6" ? "六级" : item.mode === "ielts" ? "雅思" : ""}
              {" "}Part {item.part} · {new Date(item.at * 1000).toLocaleDateString("zh-CN")}</small>
              <span lang="en">{item.question}</span></span>
          </button></li>;
        })}
      </ul>}
    {entry && <HistoryDetail key={selected} entry={entry} active={active} />}
  </>;
}
