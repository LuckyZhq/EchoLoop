import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { api, post } from "@/lib/api";

interface Video {
  id: string;
  title: string;
  bytes: number;
  height: number;
  audioOnly: boolean;
}
interface Storage {
  libraryBytes: number;
  articleBytes: number;
  videoBytes: number;
  videos: Video[];
}
interface Backup {
  folder: string;
  keep: number;
  last: number;
  lastError: string;
  files: string[];
  suggestions: { label: string; path: string }[];
}
interface Network {
  lan: boolean;
  running: boolean;
  needsRestart: boolean;
  ip: string | null;
  url: string | null;
  others: string[];
}
interface Job {
  id: string;
  stage: string;
  percent: number;
  error?: string;
  result?: { before: number; after: number };
}

const modes = [["720", "压缩到 720p"], ["480", "压缩到 480p"], ["audio", "只保留音频"]] as const;
const message = (error: unknown) => error instanceof Error ? error.message : String(error);
const bytes = (value: number) => {
  if (value < 1024) return `${value} B`;
  const unit = Math.min(Math.floor(Math.log(value) / Math.log(1024)), 4);
  return `${(value / 1024 ** unit).toFixed(1)} ${["B", "KB", "MB", "GB", "TB"][unit]}`;
};

export function DataSettings() {
  const [storage, setStorage] = useState<Storage>();
  const [storageMessage, setStorageMessage] = useState("");
  const [backup, setBackup] = useState<Backup>();
  const [backupMessage, setBackupMessage] = useState("");
  const [network, setNetwork] = useState<Network>();
  const [networkMessage, setNetworkMessage] = useState("");
  const [folder, setFolder] = useState("");
  const [keep, setKeep] = useState(10);
  const [withVideos, setWithVideos] = useState(false);
  const [backupBusy, setBackupBusy] = useState(false);
  const [networkBusy, setNetworkBusy] = useState(false);
  const [job, setJob] = useState<{ videoId: string; text: string }>();
  const [qrRevision, setQrRevision] = useState(0);
  const lifetime = useRef<AbortController | null>(null);

  function showBackup(value: Backup) {
    setBackup(value);
    setFolder(value.folder);
    setKeep(value.keep);
  }

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    api<Storage>("/api/storage", { signal: controller.signal }).then(setStorage).catch(error => {
      if (!controller.signal.aborted) setStorageMessage(message(error));
    });
    api<Backup>("/api/backup", { signal: controller.signal }).then(showBackup).catch(error => {
      if (!controller.signal.aborted) setBackupMessage(message(error));
    });
    api<Network>("/api/network", { signal: controller.signal }).then(setNetwork).catch(error => {
      if (!controller.signal.aborted) setNetworkMessage(message(error));
    });
    return () => controller.abort();
  }, []);

  async function shrink(video: Video, mode: typeof modes[number][0]) {
    const label = modes.find(option => option[0] === mode)?.[1];
    const warning = mode === "audio" ? "播放器里将只有声音、没有画面。" : "画面会变得没那么清楚。";
    if (!window.confirm(`「${video.title}」${label}？\n${warning}这一步不能撤销。`)) return;
    const signal = lifetime.current?.signal;
    setStorageMessage("");
    setJob({ videoId: video.id, text: "正在提交…" });
    try {
      const initial = await post<Job>(`/api/video/${encodeURIComponent(video.id)}/shrink`, { mode });
      while (!signal?.aborted) {
        const current = await api<Job>(`/api/jobs/${encodeURIComponent(initial.id)}`, { signal });
        if (current.stage === "error") {
          setStorageMessage(current.error || "压缩失败。");
          setJob(undefined);
          return;
        }
        if (current.stage === "done") {
          try {
            setStorage(await api<Storage>("/api/storage", { signal }));
            setStorageMessage(current.result ? `已压缩：${bytes(current.result.before)} → ${bytes(current.result.after)}。` : "压缩完成。");
            setJob(undefined);
          } catch (error) {
            if (!signal?.aborted) {
              setStorageMessage(`压缩完成，但无法刷新存储统计：${message(error)}。请刷新页面。`);
              setJob({ videoId: video.id, text: "请刷新页面" });
            }
          }
          return;
        }
        setJob({ videoId: video.id, text: current.stage === "queued" ? "排队中…" : `压缩中 ${Math.round(current.percent || 0)}%` });
        await new Promise(resolve => window.setTimeout(resolve, 800));
      }
    } catch (error) {
      if (!signal?.aborted) {
        setStorageMessage(`无法确认压缩状态：${message(error)}。任务可能仍在后台运行，请刷新后确认。`);
        setJob({ videoId: video.id, text: "状态待确认" });
      }
    }
  }

  async function saveBackup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (backupBusy) return;
    setBackupBusy(true);
    setBackupMessage("");
    const selectedFolder = folder.trim();
    const body = JSON.stringify({ folder: selectedFolder, keep });
    const save = () => fetch("/api/backup/settings", {
      method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body,
    });
    try {
      let response = await save();
      if (response.status === 404 && selectedFolder && window.confirm(`这个文件夹还不存在，要新建吗？\n${selectedFolder}`)) {
        await post("/api/backup/mkdir", { folder: selectedFolder });
        response = await save();
      }
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(result?.error || `请求失败（HTTP ${response.status}）`);
      if (!result) throw new Error("后端返回了无效响应");
      showBackup(result as Backup);
      setBackupMessage(selectedFolder ? "已保存。运行期间每天自动备份一次。" : "已关闭自动备份。");
    } catch (error) {
      setBackupMessage(message(error));
    } finally {
      setBackupBusy(false);
    }
  }

  async function backupNow() {
    setBackupBusy(true);
    setBackupMessage("正在备份…");
    try {
      showBackup(await post<Backup>("/api/backup/now", {}));
      setBackupMessage("备份完成。");
    } catch (error) {
      setBackupMessage(message(error));
    } finally {
      setBackupBusy(false);
    }
  }

  async function restore(file: File) {
    if (!window.confirm(`用「${file.name}」恢复吗？\n备份里的文件会替换现在的同名文件，被替换的文件会先另存到 data/backups 文件夹。`)) return;
    setBackupBusy(true);
    setBackupMessage("正在恢复…");
    try {
      const response = await fetch("/api/backup/import", {
        method: "POST", headers: { "Content-Type": "application/zip" }, body: file,
      });
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(result?.error || `请求失败（HTTP ${response.status}）`);
      if (!result) throw new Error("后端返回了无效响应");
      setBackupMessage(`已恢复 ${result.restored} 个文件${result.keptAside ? `，原来的 ${result.keptAside} 个文件另存在 ${result.asideFolder}` : ""}。刷新页面即可查看。`);
    } catch (error) {
      setBackupMessage(message(error));
    } finally {
      setBackupBusy(false);
    }
  }

  async function updateNetwork(lan: boolean, newKey = false) {
    if (newKey && !window.confirm("换一个访问密钥吗？\n已经扫过码的手机需要重新扫码。")) return;
    const previous = network;
    setNetworkBusy(true);
    setNetworkMessage("");
    if (!newKey && previous) setNetwork({ ...previous, lan, needsRestart: lan !== previous.running });
    try {
      setNetwork(await post<Network>("/api/network", { lan, ...(newKey ? { newKey: true } : {}) }));
      if (newKey) setQrRevision(value => value + 1);
    } catch (error) {
      try {
        setNetwork(await api<Network>("/api/network"));
        if (newKey) setQrRevision(value => value + 1);
      } catch {
        setNetwork(undefined);
      }
      setNetworkMessage(`${message(error)}。请确认手机访问设置。`);
    } finally {
      setNetworkBusy(false);
    }
  }

  async function restart() {
    if (!window.confirm("立即重启 EchoLoop？\n正在进行的任务可能会中断。")) return;
    const signal = lifetime.current?.signal;
    setNetworkBusy(true);
    setNetworkMessage("正在重启…");
    try {
      let response: Response | undefined;
      const request = new AbortController();
      const requestTimeout = window.setTimeout(() => request.abort(), 3000);
      try {
        response = await fetch("/api/restart", {
          method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: "{}", signal: request.signal,
        });
      } catch {
      } finally {
        window.clearTimeout(requestTimeout);
      }
      if (response && !response.ok) {
        const result = await response.json().catch(() => null);
        throw new Error(result?.error || `请求失败（HTTP ${response.status}）`);
      }
      const deadline = Date.now() + 20000;
      while (Date.now() < deadline && !signal?.aborted) {
        await new Promise(resolve => window.setTimeout(resolve, 500));
        if (signal?.aborted || Date.now() >= deadline) break;
        const poll = new AbortController();
        const pollTimeout = window.setTimeout(() => poll.abort(), Math.min(1500, deadline - Date.now()));
        try {
          const current = await api<Network>("/api/network", { signal: poll.signal });
          if (!signal?.aborted && !current.needsRestart) {
            setNetwork(current);
            setNetworkMessage("重启完成。");
            return;
          }
        } catch {
        } finally {
          window.clearTimeout(pollTimeout);
        }
      }
      if (!signal?.aborted) setNetworkMessage("重启后 20 秒内未能确认服务状态，请刷新页面查看。");
    } catch (error) {
      if (!signal?.aborted) setNetworkMessage(`无法确认重启状态：${message(error)}。请刷新页面查看。`);
    } finally {
      if (!signal?.aborted) setNetworkBusy(false);
    }
  }

  return <div className="space-y-4 overflow-x-clip">
    <Card className="gap-3 py-4">
      <CardHeader className="gap-1"><h2 className="text-lg font-semibold">存储空间</h2><p className="text-sm text-muted-foreground">查看资料库占用，按需压缩视频。</p></CardHeader>
      <CardContent className="space-y-3">
        {storage ? <>
          <p className="text-sm"><strong>{bytes(storage.libraryBytes + storage.articleBytes)}</strong><span className="text-muted-foreground"> · 视频 {bytes(storage.videoBytes)} · {storage.videos.length} 个</span></p>
          {storage.videos.length ? storage.videos.map(video => {
            const options = modes.filter(([mode]) => mode === "audio" ? !video.audioOnly : video.height > Number(mode));
            return <div key={video.id} className="border-t border-border py-3 space-y-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <span className="min-w-0 break-words font-medium">{video.title}</span><span className="text-sm text-muted-foreground">{video.audioOnly ? "只有音频" : `${video.height}p`} · {bytes(video.bytes)}</span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {options.length ? options.map(([mode, label]) => <Button key={mode} type="button" size="sm" variant="outline" aria-label={`${video.title}：${label}`} disabled={!!job} onClick={() => shrink(video, mode)}>{label}</Button>) : <span className="text-sm text-muted-foreground">已经很小了</span>}
                {job?.videoId === video.id && <span className="text-sm text-muted-foreground">{job.text}</span>}
              </div>
            </div>;
          }) : <p className="text-sm text-muted-foreground">还没有视频。</p>}
        </> : <p className="text-sm text-muted-foreground">{storageMessage ? "无法读取存储空间。" : "正在读取…"}</p>}
        {storageMessage && <p role="status" aria-live="polite" className="text-sm break-words">{storageMessage}</p>}
      </CardContent>
    </Card>

    <Card className="gap-3 py-4">
      <CardHeader className="gap-1"><h2 className="text-lg font-semibold">备份与恢复</h2><p className="text-sm text-muted-foreground">备份学习记录，不包含密钥和其他设置。自动备份不包含视频。</p></CardHeader>
      <CardContent className="space-y-4">
        {backup ? <>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={withVideos} onChange={event => setWithVideos(event.target.checked)} />导出时包含视频</label>
            <Button asChild size="sm" variant="outline"><a href={`/api/backup/export${withVideos ? "?videos=1" : ""}`} aria-disabled={backupBusy} onClick={event => { if (backupBusy) event.preventDefault(); }}>下载备份</a></Button>
          </div>
          <div className="space-y-2">
            <label htmlFor="data-restore" className="block text-sm font-medium">从备份恢复</label>
            <input id="data-restore" type="file" accept=".zip,application/zip" disabled={backupBusy} className="block w-full max-w-full text-sm" onChange={event => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              if (file) void restore(file);
            }} />
            <p className="text-sm text-muted-foreground">恢复前会确认，被替换的文件会先另存。</p>
          </div>
          <form className="space-y-3 border-t border-border pt-4" onSubmit={saveBackup}>
            <h3 className="font-medium">自动备份</h3>
            <p className="text-sm text-muted-foreground">填写本机文件夹的完整路径；留空可关闭自动备份。</p>
            {backup.suggestions.length > 0 && <div className="flex flex-wrap items-center gap-2"><span className="text-sm text-muted-foreground">同步文件夹：</span>{backup.suggestions.map(suggestion => <Button key={suggestion.path} type="button" size="sm" variant="outline" disabled={backupBusy} onClick={() => setFolder(suggestion.path)}>{suggestion.label}</Button>)}</div>}
            <div className="flex flex-wrap items-end gap-3">
              <label className="min-w-0 flex-1 basis-64 space-y-1 text-sm" htmlFor="data-backup-folder"><span className="block">备份文件夹</span><input id="data-backup-folder" className="plain-control w-full !max-w-none" type="text" value={folder} disabled={backupBusy} onChange={event => setFolder(event.target.value)} /></label>
              <label className="space-y-1 text-sm" htmlFor="data-backup-keep"><span className="block">保留份数</span><input id="data-backup-keep" className="plain-control w-24 !max-w-none" type="number" min="1" max="60" required value={keep} disabled={backupBusy} onChange={event => setKeep(Number(event.target.value))} /></label>
            </div>
            <div className="flex flex-wrap items-center gap-2"><Button type="submit" size="sm" disabled={backupBusy}>保存备份设置</Button><Button type="button" size="sm" variant="outline" disabled={backupBusy || !backup.folder} onClick={backupNow}>立即备份</Button></div>
            <p className="text-sm text-muted-foreground">{backup.lastError ? `上次自动备份失败：${backup.lastError}` : backup.last ? `上次备份：${new Date(backup.last * 1000).toLocaleString()} · 文件夹里有 ${backup.files.length} 份` : "还没有自动备份过。"}</p>
          </form>
        </> : <p className="text-sm text-muted-foreground">{backupMessage ? "备份设置不可用。" : "正在读取…"}</p>}
        {backupMessage && <p role="status" aria-live="polite" className="text-sm break-words">{backupMessage}</p>}
      </CardContent>
    </Card>

    <Card className="gap-3 py-4">
      <CardHeader className="gap-1"><h2 className="text-lg font-semibold">手机访问</h2><p className="text-sm text-muted-foreground">在同一局域网内使用手机访问 EchoLoop。</p></CardHeader>
      <CardContent className="space-y-3">
        {network ? <>
          <label className="flex items-center justify-between gap-3 text-sm" htmlFor="data-lan"><span>允许手机访问</span><input id="data-lan" type="checkbox" role="switch" checked={network.lan} disabled={networkBusy} onChange={event => updateNetwork(event.target.checked)} /></label>
          {network.needsRestart && <div className="flex flex-wrap items-center gap-2"><span className="text-sm text-muted-foreground">更改将在重启后生效。</span><Button type="button" size="sm" variant="outline" disabled={networkBusy} onClick={restart}>立即重启</Button></div>}
          {network.lan && network.running && network.url && <div className="space-y-3 border-t border-border pt-3">
            <p className="text-sm text-muted-foreground">请勿将访问地址或二维码分享给不信任的人。</p>
            <img src={`/api/network/qr.svg?v=${qrRevision}`} alt="手机访问二维码" width="160" height="160" />
            <p className="break-all text-sm">{network.url}</p>
            {network.others.length > 0 && <p className="break-all text-sm text-muted-foreground">手机无法连接时，可尝试这些网络地址并保留访问密钥：{network.others.join("、")}</p>}
            <Button type="button" size="sm" variant="outline" disabled={networkBusy} onClick={() => updateNetwork(true, true)}>更换访问密钥</Button>
          </div>}
          {network.lan && !network.ip && <p className="text-sm text-muted-foreground">没有找到局域网地址，请确认电脑已连接网络。</p>}
        </> : <p className="text-sm text-muted-foreground">{networkMessage ? "手机访问设置不可用。" : "正在读取…"}</p>}
        {networkMessage && <p role="status" aria-live="polite" className="text-sm break-words">{networkMessage}</p>}
      </CardContent>
    </Card>
  </div>;
}
