import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, post, routeUrl } from "@/lib/api";
import { choices, readPref, writePref } from "@/lib/preferences";
import { SettingsSection } from "./Preferences";

type SpeechKey = "csAccent" | "csStyle" | "csDisplay";
type SpeechPreferences = Record<SpeechKey, string>;
interface Profile {
  current: number | null;
  target: number | null;
  vocabSize: number | null;
  markRange: { lo: number; hi: number; perCue: number };
}
interface Goals {
  stage: { name: string };
  stageMode: string;
  quota: { newWords: number; listenMin: number; dictation: number; readMin: number };
}
const speechKeys: SpeechKey[] = ["csAccent", "csStyle", "csDisplay"];
const speechLabels: Record<SpeechKey, [string, string]> = {
  csAccent: ["默认口音", "选择美式或英式发音参考"],
  csStyle: ["音变强度", "控制弱读、缩读和自然语流变体的显示"],
  csDisplay: ["音标风格", "选择易读的学习标记或严格 IPA"],
};
function readSpeech(): SpeechPreferences {
  return { csAccent: readPref("csAccent"), csStyle: readPref("csStyle"), csDisplay: readPref("csDisplay") };
}

export function StudySettings() {
  const [profile, setProfile] = useState<Profile>();
  const [goals, setGoals] = useState<Goals>();
  const [summaryError, setSummaryError] = useState("");
  const [speech, setSpeech] = useState(readSpeech);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [speechMessage, setSpeechMessage] = useState("");
  const [speechError, setSpeechError] = useState("");
  const [unsynced, setUnsynced] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      api<Profile>("/api/profile", { signal: controller.signal }),
      api<Goals>("/api/goals", { signal: controller.signal }),
    ]).then(([profileResult, goalsResult]) => {
      if (controller.signal.aborted) return;
      if (profileResult.status === "fulfilled") setProfile(profileResult.value);
      if (goalsResult.status === "fulfilled") setGoals(goalsResult.value);
      if (profileResult.status === "rejected" || goalsResult.status === "rejected") setSummaryError("部分学习摘要读取失败，请刷新页面重试。");
    });
    api<Partial<SpeechPreferences>>("/api/settings", { signal: controller.signal }).then(saved => {
      if (controller.signal.aborted) return;
      try {
        for (const key of speechKeys) {
          if (localStorage.getItem(key) === null && choices[key].some(([value]) => value === saved[key])) {
            writePref(key, saved[key]!);
          }
        }
        setSpeech(readSpeech());
      } catch {
        setSpeechError("无法读取浏览器偏好，请检查存储权限。");
      }
    }).catch(() => {
      if (!controller.signal.aborted) setSpeechError("无法读取服务端偏好，仍可使用本浏览器的设置。");
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    const sync = () => setSpeech(readSpeech());
    window.addEventListener("storage", sync);
    window.addEventListener("pageshow", sync);
    return () => {
      controller.abort();
      window.removeEventListener("storage", sync);
      window.removeEventListener("pageshow", sync);
    };
  }, []);

  async function save(next: SpeechPreferences) {
    setBusy(true);
    setSpeechMessage("");
    setSpeechError("");
    try {
      await post("/api/settings", next);
      setUnsynced(false);
      setSpeechMessage("已保存并同步到服务端。");
    } catch (error) {
      setUnsynced(true);
      setSpeechError(`浏览器偏好已保存，但服务端同步失败：${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function change(key: SpeechKey, value: string) {
    try {
      writePref(key, value);
      const next = { ...speech, [key]: value };
      setSpeech(next);
      void save(next);
    } catch {
      setSpeechError("无法保存浏览器偏好，请检查存储权限。");
    }
  }

  const score = (value: number | null) => value == null ? "未设置" : `${value} 分`;
  return <>
    <SettingsSection title="水平、目标和每天学多少" description="学习目标及阶段配额仍在「我的目标」中调整。">
      {profile && <p className="text-sm">{profile.current == null && profile.target == null
        ? "还没有设置。做一次 5 分钟测试，或者直接选分数。"
        : `现在 ${score(profile.current)}${profile.vocabSize ? `（约 ${profile.vocabSize} 词）` : ""} → 目标 ${score(profile.target)}。${profile.markRange ? `标出词频第 ${Math.round(profile.markRange.lo)}–${Math.round(profile.markRange.hi)} 位的词，每句最多 ${profile.markRange.perCue} 个。` : ""}`}</p>}
      {goals && <p className="mt-2 text-sm text-muted-foreground">「{goals.stage.name}」阶段{goals.stageMode === "manual" ? "（手动）" : ""} · 每天 {goals.quota.newWords} 个新词 · 精听 {goals.quota.listenMin} 分钟 · 听写 {goals.quota.dictation} 句 · 精读 {goals.quota.readMin} 分钟</p>}
      {summaryError && <p role="alert" className="mt-2 text-sm text-destructive">{summaryError}</p>}
      {!profile && !goals && !summaryError && <p className="text-sm text-muted-foreground">正在读取…</p>}
      <Button asChild size="sm" variant="outline" className="mt-3"><a href={routeUrl("/goals")}>在「我的目标」里调整</a></Button>
    </SettingsSection>
    <SettingsSection title="语流音变标注" description="视频与文章页面使用这些偏好。">
      {speechKeys.map(key => <div className="preference-row" key={key}>
        <label htmlFor={"pref-" + key}><span>{speechLabels[key][0]}</span><small>{speechLabels[key][1]}</small></label>
        <select id={"pref-" + key} className="plain-control" value={speech[key]} disabled={loading || busy}
          onChange={event => change(key, event.target.value)}>
          {choices[key].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </div>)}
      {speechMessage && <p role="status" className="mt-3 text-sm text-muted-foreground">{speechMessage}</p>}
      {speechError && <p role="alert" className="mt-3 text-sm text-destructive">{speechError}</p>}
      {unsynced && <Button size="sm" variant="outline" className="mt-3" disabled={busy} onClick={() => void save(readSpeech())}>重试同步</Button>}
    </SettingsSection>
  </>;
}
