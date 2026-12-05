import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <header className="page-header">
    <div>
      <p className="page-kicker">EchoLoop</p>
      <h1>{title}</h1>
      {description && <p className="page-description">{description}</p>}
    </div>
    {actions && <div className="page-actions">{actions}</div>}
  </header>;
}

export function Notice({ kind = "info", children, retry }: { kind?: "info" | "error" | "success" | "warn"; children: ReactNode; retry?: () => void }) {
  return <div className={`page-notice ${kind}`} role={kind === "error" ? "alert" : "status"}>
    <span>{children}</span>
    {retry && <Button size="sm" variant="outline" onClick={retry}>重试</Button>}
  </div>;
}

export function EmptyState({ title, detail }: { title: string; detail?: string }) {
  return <div className="empty-state"><strong>{title}</strong>{detail && <p>{detail}</p>}</div>;
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "good" | "warn" | "info" }) {
  return <span className={`status-badge ${tone}`}>{children}</span>;
}

export function Progress({ value, label }: { value: number; label: string }) {
  const percentage = Math.min(100, Math.max(0, Number(value) || 0));
  return <div className="progress-track" role="progressbar" aria-label={label} aria-valuenow={Math.round(percentage)} aria-valuemin={0} aria-valuemax={100}>
    <div style={{ width: `${percentage}%` }} />
  </div>;
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}
