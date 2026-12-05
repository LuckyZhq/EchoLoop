import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, post } from "@/lib/api";
import { choices, readPref, writePref } from "@/lib/preferences";
import { SettingsSection } from "./Preferences";

interface AsrSettings {
  engine: "local" | "cloud";
  model: string;
  provider: string;
  cloudModel: string;
  providers: { id: string; name: string; model: string; baseUrl: string; hasKey: boolean }[];
  local: {
    sizes: Record<string, { downloaded: boolean; mb: number }>;
    target: string;
    using: string;
    override: string;
    engine: string;
    gpu: boolean;
    download: { status: string; size: string | null; percent?: number; error?: string };
  };
}

interface TtsStatus {
  status: string;
  percent?: number;
  error?: string;
}

const sizeLabels: Record<string, string> = { base: "基础", small: "小", medium: "中", large: "大" };
const sizeOptions: Record<string, string> = { base: "基础 · 最快", small: "小 · 快", medium: "中 · 较准", large: "大 · 最准" };
const neuralNames: Record<string, string> = { uk: "Kokoro · Emma（英式女声）", "uk-male": "Kokoro · George（英式男声）", us: "Kokoro · Heart（美式女声）" };
const accents: Record<string, { lang: string; names: RegExp }> = {
  uk: { lang: "en-GB", names: /Serena|Daniel|Kate|Arthur|Martha|Stephanie|Jamie|Oliver|Google UK|Sonia|Libby|Ryan|Maisie|Thomas/ },
  "uk-male": { lang: "en-GB", names: /Daniel|Arthur|Oliver|Jamie|Google UK English Male|Ryan|Thomas/ },
  us: { lang: "en-US", names: /Ava|Zoe|Allison|Samantha|Evan|Tom|Nathan|Google US|Aria|Jenny|Guy|Michelle|Alex/ },
  au: { lang: "en-AU", names: /Karen|Lee|Matilda|Catherine|Natasha|William|Gordon/ },
};
const sample = "Some planners propose a compromise: rooftop gardens that grow fresh food for local residents.";

function pickVoice(accent: string): SpeechSynthesisVoice | null {
  const wanted = accents[accent] || accents.uk;
  const voices = "speechSynthesis" in window ? window.speechSynthesis.getVoices() : [];
  return voices.map(voice => {
    const lang = voice.lang.replace("_", "-");
    let score = lang.startsWith("en") ? (lang === wanted.lang ? 100 : 0) : -100;
    if (/Premium|Enhanced|Neural|Natural/i.test(voice.name)) score += 40;
    if (/Google/.test(voice.name)) score += 20;
    if (wanted.names.test(voice.name)) score += 10;
    if (/Grandma|Grandpa|Eddy|Flo|Reed|Rocko|Sandy|Shelley|Bad News|Bells|Boing|Bubbles|Cellos|Jester|Organ|Superstar|Trinoids|Whisper|Wobble|Zarvox|Albert|Junior|Ralph|Fred|Kathy/.test(voice.name)) score -= 60;
    return { voice, score };
  }).filter(item => item.score > 0).sort((first, second) => second.score - first.score)[0]?.voice || null;
}

export function SpeechSettings() {
  const [asr, setAsr] = useState<AsrSettings>();
  const [engine, setEngine] = useState<"local" | "cloud">("local");
  const [provider, setProvider] = useState("");
  const [cloudModel, setCloudModel] = useState("");
  const [asrMessage, setAsrMessage] = useState("");
  const [asrError, setAsrError] = useState("");
  const [asrBusy, setAsrBusy] = useState(false);
  const [tts, setTts] = useState<TtsStatus>();
  const [ttsError, setTtsError] = useState("");
  const [ttsBusy, setTtsBusy] = useState(false);
  const [voice, setVoice] = useState(() => readPref("voice"));
  const [ttsEngine, setTtsEngine] = useState(() => readPref("ttsEngine"));
  const [preferenceError, setPreferenceError] = useState("");
  const [, setVoiceVersion] = useState(0);
  const [previewError, setPreviewError] = useState("");
  const asrRevision = useRef(0);
  const ttsRevision = useRef(0);
  const initialized = useRef(false);
  const audio = useRef<HTMLAudioElement | null>(null);
  const previewRevision = useRef(0);

  async function loadAsr() {
    const revision = asrRevision.current;
    try {
      const data = await api<AsrSettings>("/api/asr");
      if (revision !== asrRevision.current) return;
      setAsr(data);
      setAsrError("");
      if (!initialized.current) {
        initialized.current = true;
        setEngine(data.engine);
        setProvider(data.provider);
        setCloudModel(data.cloudModel);
      }
    } catch (error) {
      if (revision === asrRevision.current) setAsrError((error as Error).message);
    }
  }

  async function loadTts() {
    const revision = ttsRevision.current;
    try {
      const data = await api<TtsStatus>("/api/tts/status");
      if (revision === ttsRevision.current) {
        setTts(data);
        setTtsError("");
      }
    } catch (error) {
      if (revision === ttsRevision.current) setTtsError((error as Error).message);
    }
  }

  useEffect(() => {
    void loadAsr();
    void loadTts();
    const syncPreferences = () => {
      setVoice(readPref("voice"));
      setTtsEngine(readPref("ttsEngine"));
    };
    const syncVoices = () => setVoiceVersion(version => version + 1);
    const refresh = () => { syncPreferences(); void loadAsr(); void loadTts(); };
    window.addEventListener("storage", syncPreferences);
    window.addEventListener("pageshow", refresh);
    window.addEventListener("providerschange", loadAsr);
    window.speechSynthesis?.addEventListener("voiceschanged", syncVoices);
    window.speechSynthesis?.getVoices();
    return () => {
      asrRevision.current++;
      ttsRevision.current++;
      previewRevision.current++;
      audio.current?.pause();
      window.removeEventListener("storage", syncPreferences);
      window.removeEventListener("pageshow", refresh);
      window.removeEventListener("providerschange", loadAsr);
      window.speechSynthesis?.removeEventListener("voiceschanged", syncVoices);
    };
  }, []);

  useEffect(() => {
    if (asr?.local.download.status !== "downloading") return;
    const timer = window.setInterval(() => void loadAsr(), 2000);
    return () => window.clearInterval(timer);
  }, [asr?.local.download.status]);

  useEffect(() => {
    if (tts?.status !== "downloading") return;
    const timer = window.setInterval(() => void loadTts(), 1500);
    return () => window.clearInterval(timer);
  }, [tts?.status]);

  async function updateAsr(path: string, body: object, selectedEngine?: "local" | "cloud") {
    if (asrBusy) return;
    const revision = ++asrRevision.current;
    setAsrBusy(true);
    setAsrError("");
    setAsrMessage("");
    try {
      const data = await post<AsrSettings>(path, body);
      if (revision !== asrRevision.current) return;
      asrRevision.current++;
      setAsr(data);
      if (selectedEngine) {
        setEngine(data.engine);
        setProvider(data.provider);
        setCloudModel(data.cloudModel);
      }
      if (path === "/api/asr") setAsrMessage("已保存");
    } catch (error) {
      if (revision !== asrRevision.current) return;
      asrRevision.current++;
      if (selectedEngine && selectedEngine === "local") setEngine(asr?.engine || "local");
      setAsrError((error as Error).message);
    } finally {
      setAsrBusy(false);
    }
  }

  async function downloadTts() {
    if (ttsBusy) return;
    const revision = ++ttsRevision.current;
    setTtsBusy(true);
    setTtsError("");
    try {
      const data = await post<TtsStatus>("/api/tts/download", {});
      if (revision !== ttsRevision.current) return;
      ttsRevision.current++;
      setTts(data);
    } catch (error) {
      if (revision !== ttsRevision.current) return;
      ttsRevision.current++;
      setTtsError((error as Error).message);
    } finally {
      setTtsBusy(false);
    }
  }

  function changePreference(key: "voice" | "ttsEngine", value: string) {
    try {
      writePref(key, value);
      if (key === "voice") setVoice(value);
      else setTtsEngine(value);
      setPreferenceError("");
      window.dispatchEvent(new Event("echoloop-preference"));
    } catch {
      setPreferenceError("无法保存偏好，请检查浏览器存储权限。");
    }
  }

  function preview() {
    const revision = ++previewRevision.current;
    setPreviewError("");
    window.speechSynthesis?.cancel();
    audio.current?.pause();
    const systemSpeak = () => {
      if (revision !== previewRevision.current) return;
      if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
        setPreviewError("当前浏览器不支持系统语音。");
        return;
      }
      const utterance = new SpeechSynthesisUtterance(sample);
      const selected = pickVoice(voice);
      utterance.lang = selected?.lang || (accents[voice] || accents.uk).lang;
      if (selected) utterance.voice = selected;
      utterance.rate = 1;
      utterance.onerror = () => {
        if (revision === previewRevision.current) setPreviewError("系统语音播放失败，请检查浏览器和系统语音设置。");
      };
      window.speechSynthesis.speak(utterance);
    };
    if (ttsEngine === "neural" && voice in neuralNames) {
      if (tts?.status === "ready") {
        const query = new URLSearchParams({ text: sample, accent: voice, speed: "1" });
        audio.current = new Audio(`/api/tts?${query}`);
        void audio.current.play().catch(systemSpeak);
        return;
      }
      if (tts?.status === "missing") void downloadTts();
    }
    systemSpeak();
  }

  const local = asr?.local;
  const download = local?.download;
  const target = local && (asr?.model === "auto" ? local.target : asr?.model);
  const chosenProvider = asr?.providers.find(item => item.id === provider);
  const systemVoice = pickVoice(voice);
  const usingNeural = ttsEngine === "neural" && voice in neuralNames && tts?.status === "ready";
  const voiceHint = usingNeural ? `使用：${neuralNames[voice]}`
    : systemVoice ? `使用：${systemVoice.name}${/Premium|Enhanced|Neural|Natural|Google/i.test(systemVoice.name) ? "" : "。可在系统语音设置中下载增强版英文语音。"}`
    : "这台电脑没有这种口音的语音，会用默认的英文语音。";

  return <>
    <SettingsSection title="语音识别" description="视频没有字幕时，以及口语练习的录音，都用这里选的方式转成英文。">
      {!asr && !asrError && <p className="text-sm text-muted-foreground">正在读取识别设置…</p>}
      {asr && local && <>
        <div className="preference-row">
          <label htmlFor="asr-engine"><span>识别方式</span><small>本地识别不联网；云端识别连不上时自动改用本地。</small></label>
          <select id="asr-engine" className="plain-control" value={engine} disabled={asrBusy} onChange={event => {
            const next = event.target.value as "local" | "cloud";
            setEngine(next);
            setAsrError("");
            if (next === "cloud") {
              setProvider(asr.provider);
              setCloudModel(asr.cloudModel);
              const current = asr.providers.find(item => item.id === asr.provider);
              if (current && !current.hasKey && current.id !== "custom") {
                setAsrMessage("先在「服务商与密钥」里填写这个服务商的 API Key，再保存。");
                return;
              }
            }
            void updateAsr("/api/asr", { engine: next }, next);
          }}>
            <option value="local">本地</option><option value="cloud">云端</option>
          </select>
        </div>
        <div className="preference-row">
          <label htmlFor="asr-model"><span>本地识别模型</span><small>{local.override ? `环境变量 ECHOLOOP_WHISPER 指定了模型：${local.override}`
            : local.gpu ? "自动模式优先使用大模型，小模型可先用。"
            : "自动模式使用小模型；中模型更准确，但识别较慢。"}</small></label>
          <select id="asr-model" className="plain-control" value={asr.model} disabled={asrBusy} onChange={event => void updateAsr("/api/asr", { model: event.target.value })}>
            <option value="auto">自动 · {sizeLabels[local.using] || local.using}</option>
            {Object.keys(local.sizes).map(size => <option key={size} value={size}>{sizeOptions[size] || size}</option>)}
          </select>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">识别设备：{local.engine === "mlx" ? "Apple Silicon（MLX）" : local.gpu ? "NVIDIA GPU（faster-whisper）" : "CPU（faster-whisper）"} · 自动选择</p>
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {Object.entries(local.sizes).map(([size, info]) => <span key={size}>{sizeLabels[size] || size} · {info.mb >= 1000 ? `${(info.mb / 1000).toFixed(1)} GB` : `${info.mb} MB`} · {info.downloaded ? "已下载" : "未下载"}</span>)}
        </div>
        {download?.status === "downloading" && <p role="status" className="mt-3 text-sm">正在后台下载{sizeLabels[download.size || ""] || download.size}模型… {download.percent ?? 0}%</p>}
        {download?.status === "error" && <p role="alert" className="mt-3 text-sm text-destructive">下载失败：{download.error}</p>}
        {target && local.sizes[target] && !local.sizes[target].downloaded && download?.status !== "downloading" && <Button type="button" size="sm" variant="outline" className="mt-3" disabled={asrBusy} onClick={() => void updateAsr("/api/asr/download", { size: target })}>下载{sizeLabels[target] || target}模型</Button>}
        {engine === "cloud" && <form className="mt-4 space-y-3" onSubmit={event => { event.preventDefault(); void updateAsr("/api/asr", { engine: "cloud", provider, cloudModel }, "cloud"); }}>
          <div className="preference-row">
            <label htmlFor="asr-provider"><span>云端服务商</span><small>云端识别会将音频发送给所选服务商。</small></label>
            <select id="asr-provider" className="plain-control" value={provider} disabled={asrBusy} onChange={event => {
              const next = event.target.value;
              setProvider(next);
              setCloudModel(next === asr.provider ? asr.cloudModel : asr.providers.find(item => item.id === next)?.model || "");
              setAsrMessage("");
            }}>{asr.providers.map(item => <option key={item.id} value={item.id}>{item.name}{item.hasKey ? " · 已填 Key" : ""}</option>)}</select>
          </div>
          <div className="preference-row flex-wrap">
            <label htmlFor="asr-cloud-model" style={{ flex: "1 1 180px" }}><span>云端模型</span><small>使用服务商支持的语音识别模型名称。</small></label>
            <input id="asr-cloud-model" className="plain-control" style={{ flex: "1 1 160px", maxWidth: "100%" }} value={cloudModel} maxLength={200} disabled={asrBusy} onChange={event => setCloudModel(event.target.value)} />
          </div>
          <p className="text-sm text-muted-foreground">{chosenProvider?.id === "custom"
            ? `自定义 API 地址${chosenProvider.baseUrl ? "已填写" : "尚未填写"}。`
            : chosenProvider?.hasKey ? `${chosenProvider.name} 的 API Key 已填写。` : `还没有填写 ${chosenProvider?.name || "服务商"} 的 API Key。`}{" "}
            <button type="button" className="underline" onClick={() => document.getElementById("translation-providers")?.focus()}>打开服务商与密钥设置</button>
          </p>
          <Button type="submit" size="sm" disabled={asrBusy}>保存云端识别设置</Button>
        </form>}
      </>}
      {asrMessage && <p role="status" className="mt-3 text-sm text-muted-foreground">{asrMessage}</p>}
      {asrError && <p role="alert" className="mt-3 text-sm text-destructive">{asrError}</p>}
      {!asr && asrError && <Button type="button" size="sm" variant="outline" className="mt-3" onClick={() => void loadAsr()}>重试</Button>}
    </SettingsSection>
    <SettingsSection title="朗读" description="选择朗读引擎和口音，试听当前使用的声音。">
      <div className="preference-row">
        <label htmlFor="tts-engine"><span>朗读引擎</span><small>神经语音在本机生成；尚未就绪时使用系统语音。</small></label>
        <select id="tts-engine" className="plain-control" value={ttsEngine} onChange={event => changePreference("ttsEngine", event.target.value)}>{choices.ttsEngine.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      </div>
      <p role={ttsEngine === "neural" && tts?.status === "error" ? "alert" : "status"} className="mt-2 text-sm text-muted-foreground">{ttsEngine !== "neural" ? "用电脑自带的语音朗读"
        : !tts ? "正在读取语音资源状态…"
        : tts.status === "ready" ? "神经语音已就绪，在本机生成。"
        : tts.status === "downloading" ? `正在下载神经语音模型… ${tts.percent ?? 0}%`
        : tts.status === "error" ? `下载失败：${tts.error}`
        : "神经语音首次使用时需要下载模型（约 165 MB）。"}</p>
      {ttsEngine === "neural" && tts && (tts.status === "missing" || tts.status === "error") && <Button type="button" size="sm" variant="outline" className="mt-3" disabled={ttsBusy} onClick={() => void downloadTts()}>{ttsBusy ? "正在启动…" : "下载神经语音"}</Button>}
      {ttsError && <p role="alert" className="mt-3 text-sm text-destructive">{ttsError}</p>}
      {!tts && ttsError && <Button type="button" size="sm" variant="outline" className="mt-3" onClick={() => void loadTts()}>重试</Button>}
      <div className="preference-row">
        <label htmlFor="tts-voice"><span>朗读口音</span><small>{voiceHint}</small></label>
        <select id="tts-voice" className="plain-control" value={voice} onChange={event => changePreference("voice", event.target.value)}>{choices.voice.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      </div>
      <Button type="button" size="sm" variant="outline" className="mt-3" onClick={preview}>试听</Button>
      {previewError && <p role="alert" className="mt-3 text-sm text-destructive">{previewError}</p>}
      {preferenceError && <p role="alert" className="mt-3 text-sm text-destructive">{preferenceError}</p>}
    </SettingsSection>
  </>;
}
