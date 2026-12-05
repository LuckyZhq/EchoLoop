import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { api } from "@/lib/api";

interface Provider {
  id: string;
  name: string;
  baseUrl: string;
  model: string;
  hasSavedModel: boolean;
  hasApiKey: boolean;
  console: string;
}

interface Settings {
  engine: "local" | "api";
  provider: string;
  proxy: string;
  providers: Provider[];
}

interface Model {
  id: string;
  name: string;
}

interface Draft {
  provider: string;
  baseUrl: string;
  model: string;
  apiKey: string;
  clearKey: boolean;
  keepActive: boolean;
}

type Status = { text: string; error?: boolean };
type Operation = "switch" | "save" | "test" | "proxy";

const address = (value: string) => value.trim().replace(/\/+$/, "").replace(/\/chat\/completions$/, "").replace(/\/+$/, "");
const owned = (provider: Provider) => provider.hasApiKey || (provider.id === "custom" && provider.hasSavedModel && !!provider.baseUrl);
const message = (reason: unknown, key = "") => {
  const text = reason instanceof Error ? reason.message : "请求失败，请重试。";
  return key ? text.split(key).join("••••") : text;
};

export function TranslationSettings() {
  const id = useId();
  const [settings, setSettings] = useState<Settings>();
  const [loadError, setLoadError] = useState("");
  const [revision, setRevision] = useState(0);
  const [draft, setDraft] = useState<Draft>();
  const [status, setStatus] = useState<Status>({ text: "" });
  const [proxyStatus, setProxyStatus] = useState<Status>({ text: "" });
  const [proxyMode, setProxyMode] = useState("");
  const [proxyUrl, setProxyUrl] = useState("");
  const [busy, setBusy] = useState<Operation>();
  const operation = useRef<AbortController | null>(null);
  const [models, setModels] = useState<Model[]>([]);
  const [modelStatus, setModelStatus] = useState("");
  const [modelLoading, setModelLoading] = useState(false);
  const [modelRevision, setModelRevision] = useState(0);
  const provider = settings?.providers.find(item => item.id === draft?.provider);

  function showProxy(value: string) {
    setProxyMode(value === "direct" ? "direct" : value ? "custom" : "");
    setProxyUrl(value && value !== "direct" ? value : "");
  }

  useEffect(() => {
    const controller = new AbortController();
    setLoadError("");
    api<Settings>("/api/settings", { signal: controller.signal }).then(value => {
      if (controller.signal.aborted) return;
      setSettings(value);
      showProxy(value.proxy || "");
    }).catch(reason => {
      if (!controller.signal.aborted) setLoadError(message(reason));
    });
    return () => controller.abort();
  }, [revision]);

  useEffect(() => () => operation.current?.abort(), []);

  useEffect(() => {
    const controller = new AbortController();
    setModels([]);
    setModelStatus("");
    setModelLoading(false);
    if (!draft || !provider || busy) return () => controller.abort();

    const baseUrl = address(draft.baseUrl);
    let validAddress = false;
    try {
      const parsed = new URL(baseUrl);
      validAddress = ["http:", "https:"].includes(parsed.protocol) && !!parsed.hostname &&
        !parsed.username && !parsed.password && !parsed.search && !parsed.hash;
    } catch {
      validAddress = false;
    }
    if (!validAddress) {
      setModelStatus("填写有效的 API 地址后可获取模型。");
      return () => controller.abort();
    }
    const key = draft.apiKey.trim();
    const savedKey = provider.hasApiKey && baseUrl === address(provider.baseUrl);
    if (draft.clearKey || (!key && !savedKey && provider.id !== "custom")) {
      setModelStatus("填写 API Key 后可获取模型。");
      return () => controller.abort();
    }

    setModelLoading(true);
    setModelStatus("正在获取模型…");
    const timer = window.setTimeout(() => {
      api<{ models: Model[] }>("/api/settings/models", {
        method: "POST",
        body: JSON.stringify({ provider: provider.id, baseUrl, apiKey: key }),
        signal: controller.signal,
      }).then(result => {
        if (controller.signal.aborted) return;
        if (!Array.isArray(result.models) || result.models.some(model =>
          !model || typeof model.id !== "string" || typeof model.name !== "string")) {
          throw new Error("模型列表格式无效。");
        }
        setModels(result.models);
        setModelStatus(result.models.length ? `已获取 ${result.models.length} 个文本模型，也可手动填写。` : "未找到文本模型，请手动填写模型 ID。");
      }).catch(reason => {
        if (!controller.signal.aborted) setModelStatus(`${message(reason, key)} 可以手动填写模型 ID。`);
      }).finally(() => {
        if (!controller.signal.aborted) setModelLoading(false);
      });
    }, 450);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [draft?.provider, draft?.baseUrl, draft?.apiKey, draft?.clearKey, provider, busy, modelRevision]);

  function edit(item: Provider) {
    setStatus({ text: "" });
    setDraft({ provider: item.id, baseUrl: item.baseUrl, model: item.model, apiKey: "", clearKey: false, keepActive: false });
  }

  async function send<T>(kind: Operation, path: string, body: object, onSuccess: (result: T) => void) {
    if (operation.current) return;
    const controller = new AbortController();
    operation.current = controller;
    setBusy(kind);
    if (kind === "proxy") setProxyStatus({ text: "正在保存…" });
    else setStatus({ text: kind === "test" ? "正在测试连接…" : kind === "switch" ? "正在切换…" : "正在保存…" });
    try {
      const result = await api<T>(path, { method: "POST", body: JSON.stringify(body), signal: controller.signal });
      if (!controller.signal.aborted) onSuccess(result);
    } catch (reason) {
      if (!controller.signal.aborted) {
        const failure = { text: message(reason, draft?.apiKey.trim()), error: true };
        if (kind === "proxy") setProxyStatus(failure);
        else setStatus(failure);
      }
    } finally {
      if (operation.current === controller) operation.current = null;
      if (!controller.signal.aborted) setBusy(undefined);
    }
  }

  function switchProvider(item?: Provider) {
    if (item && (!owned(item) || !item.model)) {
      edit(item);
      return;
    }
    const body = item ? { engine: "api", provider: item.id, model: item.model } : { engine: "local" };
    void send<Settings>("switch", "/api/settings", body, result => {
      setSettings(result);
      setDraft(undefined);
      setStatus({ text: `已切换为${item ? item.name : "本地翻译"}，将用于下一次翻译。` });
      window.dispatchEvent(new Event("providerschange"));
    });
  }

  function submit(test: boolean) {
    if (!draft) return;
    if (!draft.model.trim() && (test || !draft.keepActive)) {
      setStatus({ text: "请选择或填写模型名称。", error: true });
      document.getElementById(`${id}-model`)?.focus();
      return;
    }
    const body = {
      engine: "api",
      provider: draft.provider,
      baseUrl: draft.baseUrl,
      model: draft.model,
      apiKey: draft.apiKey,
      clearKey: draft.clearKey,
      ...(!test && draft.keepActive ? { keepActive: true } : {}),
    };
    if (test) {
      void send<{ ok: boolean }>("test", "/api/settings/test", body, () => {
        setStatus({ text: "连接成功，可以保存设置。" });
      });
    } else {
      void send<Settings>("save", "/api/settings", body, result => {
        setSettings(result);
        setDraft(undefined);
        setStatus({ text: draft.keepActive ? "密钥已保存，当前翻译服务商不变。" : "设置已保存，将用于下一次翻译。" });
        window.dispatchEvent(new Event("providerschange"));
      });
    }
  }

  function saveProxy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const proxy = proxyMode === "custom" ? proxyUrl.trim() : proxyMode;
    if (proxyMode === "custom" && !proxy) {
      setProxyStatus({ text: "请填写代理地址。", error: true });
      document.getElementById(`${id}-proxy-url`)?.focus();
      return;
    }
    void send<Settings>("proxy", "/api/settings/proxy", { proxy }, result => {
      setSettings(result);
      showProxy(result.proxy || "");
      setProxyStatus({ text: "代理设置已保存。" });
    });
  }

  const active = settings?.engine === "api" ? settings.provider : "local";
  const activeChoice = draft?.provider || active;
  const row = (item: Provider) => (
    <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-3">
      <label className="flex min-w-0 flex-1 items-center gap-2 text-sm">
        <input type="radio" name={`${id}-provider`} value={item.id} checked={activeChoice === item.id}
          onChange={() => switchProvider(item)} />
        <span className="break-words">{item.name}</span>
        {active === item.id && <span className="text-xs text-muted-foreground">正在使用</span>}
      </label>
      {(owned(item) || active === item.id) && <Button type="button" size="sm" variant="ghost" onClick={() => edit(item)}>修改</Button>}
    </div>
  );

  return <div className="space-y-4">
    <Card className="gap-3 py-4">
      <CardHeader className="gap-1">
        <h2 id="translation-providers" tabIndex={-1} className="text-lg font-semibold">翻译模型与服务商</h2>
        <p className="text-sm text-muted-foreground">翻译、AI 批改及云端识别共用服务商密钥，密钥保存在本机服务端。</p>
      </CardHeader>
      <CardContent>
        {loadError && <div className="error-note" role="alert">{loadError} <Button type="button" size="sm" variant="outline" onClick={() => setRevision(value => value + 1)}>重试</Button></div>}
        {!settings && !loadError && <p className="text-sm text-muted-foreground" role="status">正在读取设置…</p>}
        {settings && <fieldset disabled={!!busy} className="min-w-0 space-y-4">
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">已拥有</legend>
            {settings.providers.filter(owned).map(row)}
            <div className="border-t border-border py-3">
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" name={`${id}-provider`} value="local" checked={activeChoice === "local"} onChange={() => switchProvider()} />
                本地翻译（离线） {active === "local" && <span className="text-xs text-muted-foreground">正在使用</span>}
              </label>
            </div>
          </fieldset>
          {settings.providers.some(item => !owned(item)) && <fieldset>
            <legend className="mb-2 text-sm font-semibold">未拥有</legend>
            {settings.providers.filter(item => !owned(item)).map(row)}
          </fieldset>}
          {draft && provider && <form className="space-y-4 border-t border-border pt-4" onSubmit={event => { event.preventDefault(); submit(false); }}>
            <h3 className="font-semibold">{provider.name}设置</h3>
            <div className="grid gap-4 sm:grid-cols-2">
              <label htmlFor={`${id}-base-url`} className="space-y-1 text-sm">
                <span className="block">API 地址</span>
                <input id={`${id}-base-url`} type="url" required maxLength={2048} autoComplete="off" autoCapitalize="none" spellCheck={false}
                  placeholder="https://api.example.com/v1" className="plain-control w-full !max-w-none"
                  value={draft.baseUrl} onChange={event => {
                    const value = event.target.value;
                    setDraft(current => current && { ...current, baseUrl: value, apiKey: address(value) === address(current.baseUrl) ? current.apiKey : "" });
                  }} />
              </label>
              <label htmlFor={`${id}-key`} className="space-y-1 text-sm">
                <span className="block">API Key</span>
                <input id={`${id}-key`} type="password" maxLength={4096} autoComplete="off" spellCheck={false} disabled={draft.clearKey}
                  aria-describedby={`${id}-key-hint`} className="plain-control w-full !max-w-none" value={draft.apiKey}
                  onChange={event => setDraft({ ...draft, apiKey: event.target.value })} />
                <small id={`${id}-key-hint`} className="block text-xs text-muted-foreground">
                  {provider.hasApiKey ? "已保存密钥；地址不变时留空即可继续使用。" : "密钥只提交至本机服务端。"}
                </small>
              </label>
            </div>
            {provider.console && <a className="text-sm underline" href={provider.console} target="_blank" rel="noopener noreferrer">获取 API Key ↗</a>}
            {provider.hasApiKey && <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={draft.clearKey} onChange={event => setDraft({ ...draft, clearKey: event.target.checked, apiKey: event.target.checked ? "" : draft.apiKey })} />
              保存时移除已保存的密钥
            </label>}
            <div className="space-y-2">
              <label htmlFor={`${id}-model`} className="block text-sm">模型名称</label>
              <div className="flex flex-wrap items-center gap-2">
                <input id={`${id}-model`} type="text" maxLength={200} autoComplete="off" autoCapitalize="none" spellCheck={false}
                  placeholder="填写服务商提供的模型 ID" className="plain-control min-w-0 flex-1 !max-w-none"
                  value={draft.model} onChange={event => setDraft({ ...draft, model: event.target.value })} />
                <Button type="button" size="sm" variant="outline" disabled={modelLoading} onClick={() => setModelRevision(value => value + 1)}>获取模型</Button>
              </div>
              {models.length > 0 && <select aria-label="从获取的模型中选择" className="plain-control w-full !max-w-none"
                value={models.some(model => model.id === draft.model) ? draft.model : ""}
                onChange={event => { if (event.target.value) setDraft({ ...draft, model: event.target.value }); }}>
                <option value="">选择模型或手动填写</option>
                {models.map(model => <option key={model.id} value={model.id}>{model.name && model.name.toLowerCase() !== model.id.toLowerCase() ? `${model.name} · ${model.id}` : model.id}</option>)}
              </select>}
              <p className="text-xs text-muted-foreground" role="status">{modelStatus}</p>
            </div>
            {active !== provider.id && <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={draft.keepActive} onChange={event => setDraft({ ...draft, keepActive: event.target.checked })} />
              仅保存此服务商的配置，不切换当前翻译
            </label>}
            <p className="text-xs text-muted-foreground">测试连接会向所选服务商发送一条示例文本。</p>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" size="sm">保存 API 设置</Button>
              <Button type="button" size="sm" variant="outline" onClick={() => {
                const form = document.getElementById(`${id}-base-url`) as HTMLInputElement | null;
                if (form?.reportValidity()) submit(true);
              }}>测试连接</Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => { setDraft(undefined); setStatus({ text: "" }); }}>收起</Button>
            </div>
          </form>}
        </fieldset>}
        <p className={status.error ? "mt-3 text-sm text-destructive" : "mt-3 text-sm text-muted-foreground"} role={status.error ? "alert" : "status"}>{status.text}</p>
      </CardContent>
    </Card>
    <Card className="gap-3 py-4">
      <CardHeader className="gap-1">
        <h2 className="text-lg font-semibold">网络代理</h2>
        <p className="text-sm text-muted-foreground">用于经典原著元数据查询与健康检查等外网请求，默认跟随系统或环境变量。</p>
      </CardHeader>
      <CardContent>
        <form onSubmit={saveProxy}>
          <fieldset disabled={!settings || !!busy} className="space-y-4">
            <div className="preference-row">
              <label htmlFor={`${id}-proxy-mode`}>代理方式<small>支持 HTTP、HTTPS 和 SOCKS5。</small></label>
              <select id={`${id}-proxy-mode`} className="plain-control" value={proxyMode} onChange={event => { setProxyMode(event.target.value); setProxyStatus({ text: "" }); }}>
                <option value="">自动（系统 / 环境变量）</option>
                <option value="custom">自定义代理地址</option>
                <option value="direct">直连（不使用代理）</option>
              </select>
            </div>
            {proxyMode === "custom" && <label htmlFor={`${id}-proxy-url`} className="block space-y-1 text-sm">
              <span className="block">代理地址</span>
              <input id={`${id}-proxy-url`} type="text" maxLength={512} autoComplete="off" spellCheck={false}
                placeholder="http://127.0.0.1:7897" className="plain-control w-full !max-w-none"
                value={proxyUrl} onChange={event => setProxyUrl(event.target.value)} />
            </label>}
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" size="sm">保存代理</Button>
              <span className={proxyStatus.error ? "text-sm text-destructive" : "text-sm text-muted-foreground"} role={proxyStatus.error ? "alert" : "status"}>{proxyStatus.text}</span>
            </div>
          </fieldset>
        </form>
      </CardContent>
    </Card>
  </div>;
}
