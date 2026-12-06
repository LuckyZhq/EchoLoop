import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Notice, PageHeader } from "@/components/ui/page";
import { api, legacyUrl } from "@/lib/api";
import { ShadowingPanel } from "./ShadowingPanel";
import { SpeakingHistory } from "./SpeakingHistory";
import { SpeakingTestPanel } from "./SpeakingTestPanel";
import { readSpeakingPref, writeSpeakingPref } from "./utils";
import type { SpeakingInfo, SpeakingTab } from "./types";
import "./speaking.css";

const tabs = [["shadow", "跟读打分"], ["test", "口语模考"], ["history", "练习记录"]] as const;
function initialTab(): SpeakingTab {
  const saved = readSpeakingPref("speakingTab", "shadow");
  return tabs.find(([key]) => key === saved)?.[0] ?? "shadow";
}

export function SpeakingPage() {
  const [tab, setTab] = useState(initialTab);
  const [opened, setOpened] = useState(() => new Set([tab]));
  const [info, setInfo] = useState<SpeakingInfo | null>(null);
  const [error, setError] = useState("");
  const current = useRef<AbortController | null>(null);
  const mounted = useRef(false);

  const refresh = useCallback(() => {
    if (!mounted.current) return;
    current.current?.abort();
    const controller = new AbortController();
    current.current = controller;
    setError("");
    void api<SpeakingInfo>("/api/speaking", { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setInfo(value);
    }).catch(reason => { if (!controller.signal.aborted) setError(reason.message); });
  }, []);

  useEffect(() => {
    mounted.current = true;
    refresh();
    window.addEventListener("focus", refresh);
    return () => {
      mounted.current = false;
      current.current?.abort();
      window.removeEventListener("focus", refresh);
    };
  }, [refresh]);

  const select = (next: SpeakingTab) => {
    setTab(next);
    setOpened(items => new Set(items).add(next));
    writeSpeakingPref("speakingTab", next);
    if (next === "history") refresh();
  };
  const capability = !window.isSecureContext
    ? "浏览器只允许安全页面使用麦克风。请在本机打开口语练习，或通过 HTTPS 访问。"
    : !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder ? "当前浏览器不支持录音。" : "";

  return <section data-testid="modern-speaking" className="speaking-page">
    <PageHeader title="口语练习" actions={<Button asChild size="sm" variant="outline"><a href={legacyUrl("/speaking")}>使用旧版口语练习</a></Button>} />
    {info ? <>
      <p className="speaking-meta">今天跟读 <strong>{info.shadowToday}</strong> 句
        {info.shadowAverage !== null && <> · 最近平均 <strong>{Math.round(info.shadowAverage * 100)}%</strong></>}</p>
      <nav className="speaking-actions speaking-tabs" aria-label="口语练习方式">
        {tabs.map(([id, label]) => <Button key={id} size="sm" variant="outline" aria-pressed={tab === id}
          aria-controls={`speaking-${id}`} onClick={() => select(id)}>{label}</Button>)}
      </nav>
      {tab !== "history" && <p className="speaking-meta">{info.recognizer === "cloud"
        ? "录音保存在本机。按当前设置，后端会将录音发送到你配置的云端语音识别服务。"
        : "录音保存在本机，使用设置中的本地语音识别模型。"}</p>}
      {capability && <Notice kind="warn">{capability}</Notice>}
      {error && <Notice kind="error" retry={refresh}>{error}</Notice>}
      <section id="speaking-shadow" aria-label="跟读打分" hidden={tab !== "shadow"}>
        {opened.has("shadow") && <ShadowingPanel active={tab === "shadow"} hasVideo={info.videoSentences} onSaved={refresh} />}
      </section>
      <section id="speaking-test" aria-label="口语模考" hidden={tab !== "test"}>
        {opened.has("test") && <SpeakingTestPanel active={tab === "test"} info={info} onSaved={refresh} />}
      </section>
      <section id="speaking-history" aria-label="练习记录" hidden={tab !== "history"}>
        {opened.has("history") && <SpeakingHistory active={tab === "history"} info={info} />}
      </section>
    </> : error ? <Notice kind="error" retry={refresh}>{error}</Notice> : <p role="status">正在加载口语练习…</p>}
  </section>;
}
