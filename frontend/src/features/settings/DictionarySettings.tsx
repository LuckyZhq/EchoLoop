import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardContent } from "@/components/ui/card";
import { getDictionaryStatus, type DictionaryStatus } from "@/lib/api";

const labels = { ready: "已就绪", unloaded: "待首次查询加载", missing: "文件缺失", error: "加载失败" };
export function DictionarySettings() {
  const [dictionary, setDictionary] = useState<DictionaryStatus>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setPending(true); setError("");
    getDictionaryStatus(controller.signal).then(value => { if (!controller.signal.aborted) setDictionary(value); }).catch(reason => {
      if (!controller.signal.aborted) { setDictionary(undefined); setError(String(reason instanceof Error ? reason.message : reason)); }
    }).finally(() => { if (!controller.signal.aborted) setPending(false); });
    return () => controller.abort();
  }, [revision]);
  const status = dictionary?.exists === false ? "missing" : dictionary?.status;
  return (
    <Card className="gap-4 py-5">
      <CardHeader className="gap-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">本地词典</h2>
          <Button size="sm" variant="outline" disabled={pending} onClick={() => setRevision(n => n+1)}>刷新状态</Button>
        </div>
        <p className="text-sm text-muted-foreground">英英释义固定使用朗文英汉双解词典。此处仅展示状态，不支持导入、删除或切换。</p>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap justify-between gap-3 border-t border-border pt-4" aria-live="polite">
          <div className="min-w-0 flex-1">
            <p className="font-semibold">朗文当代英语词典英汉双解词典</p>
            {dictionary && <p className="mt-2 break-all text-xs text-muted-foreground">{dictionary.path}</p>}
          </div>
          <span data-testid="dictionary-status" data-status={status} className="status-label text-sm">{pending ? "正在检查…" : error ? "无法读取" : status ? labels[status] : "未知状态"}</span>
        </div>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {dictionary?.error && status === "error" && <p role="alert" className="break-all text-sm text-destructive">{dictionary.error}</p>}
        <p className="text-xs leading-relaxed text-muted-foreground">请在固定位置放置个人合法持有的指定版本词库；词库不随 EchoLoop 分发。</p>
      </CardContent>
    </Card>
  );
}
