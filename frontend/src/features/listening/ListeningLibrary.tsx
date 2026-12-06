import { useEffect, useRef, useState, type ClipboardEvent, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { Badge, EmptyState, Notice, PageHeader, Progress } from "@/components/ui/page";
import { api, legacyUrl, routeUrl } from "@/lib/api";
import { subscribeJob, type JobState } from "@/lib/jobs";
import { fmtTime } from "@/lib/legacy";
import { choices, readPref, writePref } from "@/lib/preferences";

interface Video {
  id: string; title: string; uploader?: string; preview?: { full?: number }; duration?: number; thumbnail?: string;
  created?: number; cueCount: number; phraseCount: number; subtitleSource?: string; translator?: string; translatorModel?: string;
  translationStatus?: string; translationFallbackReason?: string; lang?: string; aligned?: boolean; bytes?: number;
  lastWatchedAt?: number; lastWatchedTime?: number;
}
interface Provider { id: string; name: string; baseUrl: string; model: string; hasApiKey: boolean; hasSavedModel?: boolean }
interface Settings { engine: "local" | "api"; provider: string; model?: string; providers: Provider[] }
interface Model { id: string; name: string }

const STEPS = ["读取视频信息", "下载视频", "获取英文字幕", "翻译字幕", "标注重点"];
const qualities = choices.quality;
const statusLabel: Record<string, [string, "neutral" | "good" | "warn" | "info"]> = {
  local: ["本地翻译", "info"], partial_local: ["部分本地翻译", "info"], none: ["未翻译", "warn"],
  partial_none: ["部分未翻译", "warn"], official: ["官方翻译", "good"], partial_official: ["部分官方翻译", "good"],
};
const canRetranslate = (status?: string) => ["none", "partial_none", "local", "partial_local"].includes(status || "");
const translatorName = (video: Video) => video.translator === "local" ? "本地翻译" : (video.translatorModel || "API 翻译");
const languageName = (code?: string) => !code || code === "zh-CN" ? "中文" : code === "en" ? "英文" : code === "ja" ? "日文" : code === "ko" ? "韩文" : code;
function translatorLabel(provider: Provider, model: string, apiName = "") {
  const officialDeepSeek = provider.id === "deepseek" && /^https:\/\/api\.deepseek\.com(?:\/v1)?\/?$/.test(provider.baseUrl);
  if (officialDeepSeek && ["deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"].includes(model)) return "DeepSeek V4.1 Flash";
  if (apiName && apiName !== model) return apiName.replace(/[-_]+/g, " ");
  return `${provider.name.split(" · ")[0].replace(/ API$/, "")} · ${model}`;
}

export function ListeningLibrary() {
  const [videos, setVideos] = useState<Video[]>([]);
  const [query, setQuery] = useState("");
  const [url, setUrl] = useState("");
  const [quality, setQuality] = useState(() => readPref("quality"));
  const [overwrite, setOverwrite] = useState(false);
  const [settings, setSettings] = useState<Settings>();
  const [models, setModels] = useState<Record<string, Model[]>>({});
  const [job, setJob] = useState<JobState | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<Video | null>(null);
  const [confirmRetranslate, setConfirmRetranslate] = useState<Video | null>(null);
  const stopJob = useRef<(() => void) | null>(null);
  const openTimer = useRef(0);

  const loadVideos = () => {
    setLoading(true);
    api<Video[]>("/api/library").then(setVideos).catch(reason => setError(String(reason.message || reason))).finally(() => setLoading(false));
  };
  useEffect(() => {
    loadVideos();
    api<Settings>("/api/settings").then(value => {
      setSettings(value);
      const usable = value.providers.filter(provider => provider.baseUrl && provider.model && (provider.hasApiKey || provider.id === "custom"));
      void Promise.all(usable.map(async provider => [provider.id, (await api<{ models: Model[] }>("/api/settings/models", { method: "POST", body: JSON.stringify({ provider: provider.id, baseUrl: provider.baseUrl }) }).catch(() => ({ models: [] }))).models] as const))
        .then(entries => setModels(Object.fromEntries(entries)));
    }).catch(() => undefined);
    const syncQuality = (event?: StorageEvent) => { if (!event || event.key === null || event.key === "quality") setQuality(readPref("quality")); };
    const onPageShow = () => syncQuality();
    window.addEventListener("storage", syncQuality);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      stopJob.current?.();
      window.clearTimeout(openTimer.current);
      window.removeEventListener("storage", syncQuality);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, []);

  const trackJob = (initial: JobState, stay = false) => {
    stopJob.current?.();
    window.clearTimeout(openTimer.current);
    setJob(initial);
    stopJob.current = subscribeJob(initial.id, {
      onUpdate: setJob,
      onDone: value => {
        setBusy(false);
        setJob(value);
        loadVideos();
        setNotice(stay ? "已重新翻译。" : "处理完成。");
        if (!stay && value.videoId && !value.translationFallbackReason) {
          openTimer.current = window.setTimeout(() => { location.href = routeUrl(`/player/${encodeURIComponent(String(value.videoId))}`); }, 700);
        }
      },
      onError: reason => { setBusy(false); setError(reason.message); },
    });
  };

  const beginImport = async (linkValue: string, replace: boolean) => {
    if (busy) return;
    const link = linkValue.trim();
    if (!/^https?:\/\//i.test(link)) { setError("请粘贴以 http(s):// 开头的视频链接"); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await api<JobState>("/api/import", { method: "POST", body: JSON.stringify({ url: link, quality, overwrite: replace }) });
      trackJob(created);
    } catch (reason) {
      setBusy(false); setError(String((reason as Error).message || reason));
    }
  };
  const start = (event?: FormEvent) => { event?.preventDefault(); void beginImport(url, overwrite); };
  const pasteUrl = (event: ClipboardEvent<HTMLInputElement>) => {
    const text = event.clipboardData.getData("text").trim();
    if (/^https?:\/\/\S+$/i.test(text)) {
      setUrl(text);
      window.setTimeout(() => void beginImport(text, overwrite), 60);
    }
  };
  const paste = async () => {
    try {
      const text = (await navigator.clipboard.readText()).trim();
      setUrl(text);
      if (/^https?:\/\//i.test(text) && !busy) await beginImport(text, overwrite);
      else if (!/^https?:\/\//i.test(text)) setError("剪贴板里不是链接");
    } catch { setError("浏览器不允许读取剪贴板，请直接在输入框按 Ctrl+V"); }
  };
  const changeQuality = (value: string) => { setQuality(value); writePref("quality", value); };
  const switchTranslator = async (value: string) => {
    if (!settings || value === "__manage") { location.href = legacyUrl("/settings/services#translation"); return; }
    const [provider, model] = value.split("|");
    const body = value === "local" ? { engine: "local" } : { engine: "api", provider, model };
    try {
      setSettings(await api<Settings>("/api/settings", { method: "POST", body: JSON.stringify(body) }));
      setNotice(value === "local" ? "已切换为本地翻译。" : "已切换翻译模型。");
    } catch (reason) { setError(String((reason as Error).message || reason)); }
  };
  const remove = async () => {
    if (!confirmDelete) return;
    setBusy(true);
    try {
      await api(`/api/video/${encodeURIComponent(confirmDelete.id)}`, { method: "DELETE" });
      setConfirmDelete(null); setNotice("视频已删除，错句和收藏词句已保留。"); loadVideos();
    } catch (reason) { setError(String((reason as Error).message || reason)); }
    finally { setBusy(false); }
  };
  const retranslate = async () => {
    if (!confirmRetranslate) return;
    setBusy(true); setError("");
    try {
      const created = await api<JobState>(`/api/video/${encodeURIComponent(confirmRetranslate.id)}/retranslate`, { method: "POST" });
      setConfirmRetranslate(null); trackJob(created, true);
    } catch (reason) { setBusy(false); setError(String((reason as Error).message || reason)); }
  };

  const shown = videos.filter(video => !query.trim() || `${video.title} ${video.uploader || ""}`.toLowerCase().includes(query.trim().toLowerCase()));
  const currentTranslator = settings ? settings.engine === "api" ? `${settings.provider}|${settings.model || ""}` : "local" : "";
  const usable = settings?.providers.filter(provider => provider.baseUrl && provider.model && (provider.hasApiKey || provider.id === "custom")) ?? [];
  const stageIndex = Math.max(0, Number(job?.stageIndex) || 0);
  const pct = job ? (job.stage === "done" ? 100 : job.stage === "error" ? 0 : Math.round(((stageIndex + Math.max(0, Number(job.percent) || 0) / 100) / STEPS.length) * 100)) : 0;
  const jobStatus = job ? (job.stage === "queued" ? "排队中 · 本机会依次处理任务" : job.stage === "transcribe" ? "获取英文字幕 · 本地语音识别可能需要几分钟" : String(job.stageLabel || job.stage || "")) : "";
  const fallbackEmpty = job?.translationStatus === "none" || job?.translationStatus === "partial_none";

  return <div className="page-stack" data-testid="listening-library">
    <PageHeader title="视频精听" description="粘贴视频或播客链接，生成双语字幕、重点词句和听写练习。" actions={<span className="text-sm text-muted-foreground">{videos.length ? `${videos.length} 个视频` : ""}</span>} />
    <section className="import-panel" aria-labelledby="import-title">
      <div className="section-heading"><h2 id="import-title">导入新视频</h2><span className="text-xs text-muted-foreground">本机处理，支持 YouTube、Bilibili 等公开链接</span></div>
      <form onSubmit={start} className="import-form">
        <div className="url-row"><input type="url" value={url} onChange={event => setUrl(event.target.value)} onPaste={pasteUrl} placeholder="粘贴视频或播客链接…" aria-label="视频链接" disabled={busy} /><Button type="button" variant="outline" disabled={busy} onClick={paste}>粘贴链接</Button><Button type="submit" disabled={busy}>{busy ? "处理中…" : "开始导入"}</Button></div>
        <p className="text-xs text-muted-foreground">在输入框按 Ctrl+V 可自动开始。缺少英文字幕时会在本机转写。</p>
        <div className="form-row">
          <label>下载画质<select value={quality} onChange={event => changeQuality(event.target.value)} disabled={busy}>{qualities.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label>翻译模型<select value={currentTranslator} onChange={event => switchTranslator(event.target.value)} disabled={busy || !settings}>{!settings && <option>正在读取…</option>}<option value="local">本地翻译（离线）</option>{usable.map(provider => {
            const items = [...(models[provider.id] || [])];
            for (const id of [provider.model, provider.id === settings?.provider ? settings.model : ""]) if (id && !items.some(model => model.id === id)) items.unshift({ id, name: "" });
            const options = items.slice(0, 16).map(model => <option key={`${provider.id}|${model.id}`} value={`${provider.id}|${model.id}`}>{translatorLabel(provider, model.id, model.name)}</option>);
            return usable.length > 1 ? <optgroup key={provider.id} label={provider.name.split(" · ")[0].replace(/ API$/, "")}>{options}</optgroup> : options;
          })}<option value="__manage">{usable.length ? "添加或管理模型…" : "添加 API 模型…"}</option></select></label>
          <label className="checkbox-label"><input type="checkbox" checked={overwrite} onChange={event => setOverwrite(event.target.checked)} disabled={busy} /> 覆盖已有视频</label>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        {notice && <Notice kind="success">{notice}</Notice>}
      </form>
      {job && <div className="job-card" data-testid="import-job">
        <div className="job-heading"><div><strong>{job.title || job.url || "正在处理"}</strong><p role="status">{jobStatus}</p></div><span>{Math.round(pct)}%</span></div>
        <Progress value={pct} label="导入进度" />
        <ol className="steps">{STEPS.map((step, index) => {
          const done = job.stage === "done" || index < stageIndex;
          return <li key={step} className={`step${done ? " done" : index === stageIndex ? " cur" : ""}`} aria-current={index === stageIndex ? "step" : undefined}><span className="step-icon" aria-hidden="true">{done ? "✓" : ""}</span>{step}</li>;
        })}</ol>
        {job.error && <Notice kind="error">{job.error}</Notice>}
        {job.exists && !busy && <Notice kind="info">已在资料库中。<button className="text-link" type="button" onClick={() => { setOverwrite(true); void beginImport(url || String(job.url || ""), true); }}>覆盖并重新处理</button></Notice>}
        {job.translationFallbackReason && job.stage === "done" && <Notice kind="warn">{fallbackEmpty
          ? `API 与本地翻译均未成功（${String(job.translationFallbackReason)}），已导入视频与英文字幕，可点击「重新翻译」补充中文。`
          : `API 翻译未成功（${String(job.translationFallbackReason)}），已自动改用本地翻译完成导入。`}<a className="text-link" href={legacyUrl("/settings/services#translation")}>翻译设置</a></Notice>}
        {job.videoId && job.stage === "done" && <Button asChild size="sm" variant="outline"><a href={routeUrl(`/player/${encodeURIComponent(String(job.videoId))}`)}>打开视频</a></Button>}
        <details open={job.stage === "error"}><summary>处理日志</summary><pre>{Array.isArray(job.log) ? job.log.join("\n") : ""}</pre></details>
      </div>}
    </section>
    <section aria-labelledby="library-title">
      <div className="section-heading"><h2 id="library-title">视频资料库</h2><input className="inline-search" value={query} onChange={event => setQuery(event.target.value)} placeholder="筛选标题或作者" aria-label="筛选视频资料库" /></div>
      {loading ? <p role="status" className="text-sm text-muted-foreground">正在读取资料库…</p> : shown.length ? <div className="library-grid">{shown.map(video => {
        const [label, tone] = statusLabel[video.translationStatus || ""] || [video.translationStatus || "未知状态", "neutral"];
        return <article className="library-card" key={video.id}>
          <a className="library-cover" href={routeUrl(`/player/${encodeURIComponent(video.id)}`)}>
            {video.thumbnail ? <img src={video.thumbnail} alt="" loading="lazy" /> : <span className="cover-placeholder">视频</span>}
            <span className="cover-time">{fmtTime(video.duration ?? 0)}</span>
          </a>
          <div className="library-body">
            <a className="library-title" href={routeUrl(`/player/${encodeURIComponent(video.id)}`)}>{video.title}<Badge tone={tone}>{label}</Badge></a>
            {video.uploader && <p className="text-xs text-muted-foreground">{video.uploader}</p>}
            {video.preview && <p className="preview-note" title="这个视频要登录会员才能看全，没登录时平台只给试看片段">仅试看片段 · 完整 {fmtTime(video.preview.full ?? 0)}</p>}
            <p className="text-xs text-muted-foreground">{video.cueCount} 句字幕 · {video.phraseCount} 个重点短语{video.bytes ? ` · ${video.bytes > 1e9 ? (video.bytes / 1e9).toFixed(1) + " GB" : Math.max(1, Math.round(video.bytes / 1e6)) + " MB"}` : ""}</p>
            {video.lastWatchedAt ? <p className="text-xs text-muted-foreground">上次看到 {fmtTime(video.lastWatchedTime ?? 0)}</p> : null}
          </div>
          <div className="library-actions">
            <span className="text-xs text-muted-foreground">英文：{video.subtitleSource === "whisper" ? "本机识别" : "平台字幕"} · {languageName(video.lang)}：{video.translationStatus === "none" ? "未翻译" : translatorName(video)}</span>
            {canRetranslate(video.translationStatus) && <Button size="xs" variant="outline" onClick={() => setConfirmRetranslate(video)} disabled={busy}>重新翻译</Button>}
            <Button size="xs" variant="ghost" onClick={() => setConfirmDelete(video)} disabled={busy}>删除</Button>
          </div>
        </article>;
      })}</div> : <EmptyState title={query ? "没有匹配的视频" : "还没有视频"} detail="导入后，视频会出现在这里。" />}
    </section>
    <ConfirmDialog open={!!confirmDelete} title="删除这个视频及其字幕？" description="错句和收藏的词句会保留，连同这几句的原声。" confirmLabel="删除" danger busy={busy} onConfirm={remove} onOpenChange={open => !open && setConfirmDelete(null)} />
    <ConfirmDialog open={!!confirmRetranslate} title={`重新翻译 ${confirmRetranslate?.title || "这个视频"}？`} description={`将处理 ${confirmRetranslate?.cueCount || 0} 句字幕，并使用当前设置的翻译模型。`} confirmLabel="重新翻译" busy={busy} onConfirm={retranslate} onOpenChange={open => !open && setConfirmRetranslate(null)} />
  </div>;
}
