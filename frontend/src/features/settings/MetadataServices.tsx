import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { SettingsSection } from "./Preferences";

const AUTO_KEY = "echoloop.metadataServices.autoCheck";
const CACHE_KEY = "echoloop.metadataServices.lastHealth";
const STATUS: Record<string, string> = {
  available: "可用", slow: "较慢", rate_limited: "限流冷却", unavailable: "不可用",
  invalid_response: "响应异常", http_error: "HTTP 错误",
};
interface Service {
  provider: string;
  name?: string;
  role: string;
  status: string;
  elapsedMs?: number;
  checkedAt?: string;
  httpStatus?: number;
  message?: string;
}
interface Health { checkedAt: string; services: Service[] }
function cachedHealth(): Health | null {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(CACHE_KEY) || "null");
    return value && typeof value === "object" && "services" in value && Array.isArray(value.services) ? value as Health : null;
  } catch {
    return null;
  }
}
function autoEnabled() {
  try { return localStorage.getItem(AUTO_KEY) !== "0"; } catch { return true; }
}
function isStale(value: Health | null) {
  const time = Date.parse(value?.checkedAt || "");
  return !Number.isFinite(time) || Date.now() - time > 5 * 60_000;
}
function checkedTime(value: string | undefined) {
  const date = new Date(value || "");
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleTimeString();
}

export function MetadataServices() {
  const [health, setHealth] = useState(cachedHealth);
  const [auto, setAuto] = useState(autoEnabled);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);

  const check = useCallback(async () => {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setChecking(true);
    setError("");
    try {
      const value = await api<Health>("/api/metadata-services/health", { signal: controller.signal });
      if (controller.signal.aborted) return;
      setHealth(value);
      try { localStorage.setItem(CACHE_KEY, JSON.stringify(value)); } catch {}
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) setChecking(false);
    }
  }, []);

  useEffect(() => () => {
    const controller = request.current;
    request.current = null;
    controller?.abort();
  }, []);
  useEffect(() => {
    if (!auto) return;
    const onVisible = () => {
      if (!document.hidden && isStale(cachedHealth())) void check();
    };
    onVisible();
    const timer = window.setInterval(() => { if (!document.hidden) void check(); }, 30 * 60_000);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [auto, check]);
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === AUTO_KEY) setAuto(autoEnabled());
      if (event.key === CACHE_KEY) setHealth(cachedHealth());
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);

  function toggleAuto(enabled: boolean) {
    try {
      localStorage.setItem(AUTO_KEY, enabled ? "1" : "0");
      setAuto(enabled);
      setError("");
    } catch {
      setError("无法保存自动检查偏好，请检查浏览器存储权限。");
    }
  }

  return <SettingsSection title="图书元数据服务" description="检查经典原著元数据的主数据源与备用数据源。">
    <div className="preference-row">
      <label htmlFor="metadata-auto"><span>自动检查</span><small>进入设置时检查过期结果，保持打开时每 30 分钟检查一次</small></label>
      <input id="metadata-auto" type="checkbox" checked={auto} onChange={event => toggleAuto(event.target.checked)} />
    </div>
    <Button size="sm" variant="outline" className="mt-3" disabled={checking} onClick={() => void check()}>
      {checking ? "检查中…" : "立即检查全部"}
    </Button>
    <span role="status" className="sr-only">{checking ? "正在检查元数据服务" : health ? "元数据服务检查结果已更新" : ""}</span>
    {error && <p role="alert" className="mt-3 text-sm text-destructive">{error}</p>}
    {!health?.services?.length ? <p className="mt-3 text-sm text-muted-foreground">尚未检查</p>
      : <ul className="mt-3 divide-y divide-border">
        {health.services.map(service => <li key={service.provider} className="py-2 text-sm">
          <strong>{service.name || service.provider}</strong>
          <span className="ml-2 text-muted-foreground">{service.role === "primary" ? "主数据源" : "备用数据源"}</span>
          <p className="mt-1 text-muted-foreground">
            {STATUS[service.status] || service.status || "未知"} · 耗时 {typeof service.elapsedMs === "number" ? `${service.elapsedMs} ms` : "—"} · 检查于 {checkedTime(service.checkedAt || health.checkedAt)}
            {" · "}{service.status === "available" || service.status === "slow" ? `HTTP ${service.httpStatus || 200}` : [service.httpStatus ? `HTTP ${service.httpStatus}` : "", service.message].filter(Boolean).join(" · ") || "连接失败"}
          </p>
        </li>)}
      </ul>}
  </SettingsSection>;
}
