export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, { ...options, headers: { Accept: "application/json", "X-EchoLoop-UI": "zh-CN", ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers } });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.error || `请求失败（HTTP ${response.status}）`);
  if (data === null) throw new Error("后端返回了无效响应");
  if (options.method && options.method !== "GET" && /^\/api\/(?:vocab|sentences|known|profile)(?:\/|$)/.test(path)) {
    try { localStorage.setItem("echoloop:study-change", `${Date.now()}:${path.split("/")[2]}`); } catch { /* optional cross-tab update */ }
  }
  return data as T;
}
export function post<T>(path: string, body: object): Promise<T> {
  return api<T>(path, { method: "POST", body: JSON.stringify(body) });
}
export interface DictionaryStatus {
  id: string;
  name: string;
  path: string;
  exists: boolean;
  enabled: boolean;
  status: "ready" | "unloaded" | "missing" | "error";
  error?: string | null;
}
export async function getDictionaryStatus(signal?: AbortSignal): Promise<DictionaryStatus> {
  const data = await api<{ dictionaries?: DictionaryStatus[] }>("/api/settings/dictionaries", { signal });
  const dictionary = data.dictionaries?.find(item => item.id === "ldoce");
  if (!dictionary) throw new Error("后端未返回固定朗文词典状态，请检查 EchoLoop 版本。");
  return dictionary;
}
export function legacyUrl(path: string) {
  // Only accept local absolute paths from backend data.
  if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\")) return "#/home";
  return import.meta.env.DEV ? new URL(path, import.meta.env.VITE_ECHOLOOP_BACKEND || "http://127.0.0.1:8765").href : path;
}
export function routeUrl(path: string) {
  if (/^\/player\/[A-Za-z0-9_-]{1,80}(?:\?[^#\\]*)?$/.test(path)) return `#${path}`;
  const routes: Record<string, string> = {
    "/listening": "#/listening",
    "/reading": "#/reading",
    "/wordbook": "#/wordbook",
    "/vocab": "#/vocab",
    "/sentences": "#/sentences",
    "/mistakes": "#/mistakes",
    "/goals": "#/goals",
    "/review": "#/review",
    "/knowledge": "#/knowledge",
    "/speaking": "#/speaking",
    "/writing": "#/writing",
  };
  if (path === "/reading" || path.startsWith("/reading?")) return `#${path}`;
  if (path.startsWith("/reading/")) {
    const [base, hash] = path.split("#");
    const [articlePath, query] = base.split("?");
    const id = articlePath.slice("/reading/".length);
    const sentence = hash?.match(/^s(\d+)$/)?.[1] ?? new URLSearchParams(query || "").get("sentence");
    return `#/reader/${id}${sentence && /^\d+$/.test(sentence) ? `?s=${sentence}` : ""}`;
  }
  return routes[path] ?? legacyUrl(path);
}
