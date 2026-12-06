import { Button } from "@/components/ui/button";
import { fmtTime } from "@/lib/legacy";
import type { useAudioRecorder } from "./useAudioRecorder";

export type Recorder = ReturnType<typeof useAudioRecorder>;

export function recordingActive(phase: Recorder["phase"]) {
  return phase === "requesting" || phase === "recording" || phase === "stopping" || phase === "recognizing";
}

export function RecordButton({ recorder, label, disabled, action }: {
  recorder: Recorder; label: string; disabled?: boolean; action: () => void;
}) {
  const labels = { requesting: "取消麦克风申请", recording: "停止录音", stopping: "正在结束录音…", recognizing: "正在识别…" };
  const phase = recorder.phase;
  return <Button size="sm" disabled={!recorder.supported || disabled || phase === "stopping" || phase === "recognizing"}
    variant={phase === "recording" ? "destructive" : "default"} onClick={action}>
    {phase in labels ? labels[phase as keyof typeof labels] : label}
  </Button>;
}

export function RecordingStatus({ recorder, limit }: { recorder: Recorder; limit: number }) {
  const phase = recorder.phase;
  return <>
    {phase === "requesting" && <p role="status">正在申请麦克风权限…</p>}
    {phase === "stopping" && <p role="status">正在收尾录音…</p>}
    {phase === "recognizing" && <p role="status">正在识别…</p>}
    {phase === "recording" && <div className="speaking-meter">
      <span role="status">录音中</span><span aria-label="录音计时">{fmtTime(recorder.elapsed)} / {fmtTime(limit)}</span>
      <meter ref={recorder.meter} min={0} max={1} aria-label="麦克风电平" className="speaking-level" />
    </div>}
    {recorder.error && <p className="speaking-error" role="alert">{recorder.error}</p>}
  </>;
}
