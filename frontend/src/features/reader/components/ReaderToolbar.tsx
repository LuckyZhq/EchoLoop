import type { ReaderPreferences } from "../types";

interface Props {
  preferences: ReaderPreferences;
  focusOpen: boolean;
  speaking: boolean;
  chapterAvailable: boolean;
  retranslating: boolean;
  onChange: (patch: Partial<ReaderPreferences>) => void;
  onFocus: () => void;
  onChapter: () => void;
  onSpeak: () => void;
  onStop: () => void;
  onRetranslate: () => void;
  onSummary: () => void;
}

export function ReaderToolbar({
  preferences,
  focusOpen,
  speaking,
  chapterAvailable,
  retranslating,
  onChange,
  onFocus,
  onChapter,
  onSpeak,
  onStop,
  onRetranslate,
  onSummary,
}: Props) {
  return <div className="reader-toolbar" role="toolbar" aria-label="阅读工具栏">
    <div className="reader-tool-group reader-mode-segment" role="group" aria-label="阅读模式">
      <button type="button" aria-pressed={!preferences.paged} onClick={() => onChange({ paged: false })}>滚动</button>
      <button type="button" aria-pressed={preferences.paged} onClick={() => onChange({ paged: true })}>书页</button>
    </div>
    <div className="reader-tool-group">
      <button type="button" aria-pressed={preferences.bilingual} onClick={() => onChange({ bilingual: !preferences.bilingual })}>双语</button>
      <button type="button" aria-pressed={focusOpen} onClick={onFocus}>逐句</button>
      {chapterAvailable && <button type="button" onClick={onChapter} aria-haspopup="dialog">目录</button>}
    </div>
    <div className="reader-tool-group">
      <button type="button" aria-pressed={preferences.marks} onClick={() => onChange({ marks: !preferences.marks })} title="标注模式（M）">标注</button>
      <button type="button" aria-pressed={preferences.connectedSpeech} onClick={() => onChange({ connectedSpeech: !preferences.connectedSpeech })}>连读</button>
      <button type="button" aria-pressed={preferences.eyeCare} onClick={() => onChange({ eyeCare: !preferences.eyeCare })}>护眼</button>
    </div>
    <div className="reader-tool-group reader-size-group" role="group" aria-label="字号">
      <button type="button" onClick={() => onChange({ textSize: Math.max(0.8, Math.round((preferences.textSize - 0.1) * 10) / 10) })} disabled={preferences.textSize <= 0.8} aria-label="缩小字号">A−</button>
      <span aria-live="polite">{Math.round(preferences.textSize * 100)}%</span>
      <button type="button" onClick={() => onChange({ textSize: Math.min(1.8, Math.round((preferences.textSize + 0.1) * 10) / 10) })} disabled={preferences.textSize >= 1.8} aria-label="放大字号">A+</button>
    </div>
    <div className="reader-tool-group reader-tool-end">
      <button type="button" aria-pressed={speaking} onClick={speaking ? onStop : onSpeak}>{speaking ? "停止" : "朗读"}</button>
      <button type="button" onClick={onSummary}>小结</button>
      <button type="button" onClick={onRetranslate} disabled={retranslating}>{retranslating ? "重译中…" : "重译"}</button>
    </div>
  </div>;
}
