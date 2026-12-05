import { useMemo, type RefObject } from "react";
import type { useDictionary } from "@/features/dictionary/useDictionary";
import type { Note, Source } from "@/features/dictionary/types";
import type { CSData, Payload, Rule } from "@/features/knowledge/ConnectedLine";
import type { ReaderCue, ReaderHighlight, ReaderImage, ReaderMark, ReaderPage, ReaderUnit } from "../types";
import { ReaderSentence } from "./ReaderSentence";

interface Props {
  unit: ReaderUnit;
  cues: ReaderCue[];
  page: ReaderPage | null;
  pages: ReaderPage[];
  pageIndex: number;
  paged: boolean;
  bilingual: boolean;
  marksOn: boolean;
  marksFor: (cue: ReaderCue) => ReaderMark[];
  highlights: ReaderHighlight[];
  dictionary: ReturnType<typeof useDictionary>;
  source: Source;
  selected: number;
  savedSentences: Set<string>;
  connectedSpeechOn: boolean;
  connectedSpeechData: Record<number, CSData>;
  connectedSpeechPayload: Payload | null;
  paperRef: RefObject<HTMLElement | null>;
  measureRef: RefObject<HTMLElement | null>;
  onSelect: (cue: ReaderCue) => void;
  onWord: (anchor: HTMLElement, word: string, cue: ReaderCue) => void;
  onNote: (anchor: HTMLElement, note: Note, cue: ReaderCue) => void;
  onHighlight: (highlight: ReaderHighlight, anchor: HTMLElement) => void;
  onLesson: (cue: ReaderCue) => void;
  onSpeak: (cue: ReaderCue) => void;
  onCopy: (cue: ReaderCue) => void;
  onToggleSentence: (cue: ReaderCue) => void;
  onConnectedSpeech: (cue: ReaderCue) => void;
  onRule: (rule: Rule) => void;
  onLayoutChange: () => void;
  onPage: (page: number) => void;
  onPrevious: () => void;
  onNext: () => void;
  onImage: (image: ReaderImage) => void;
  onComplete: () => void;
  onSummary: () => void;
  completed: boolean;
}

function imageSource(image: ReaderImage) {
  return image.url || image.local_path || "";
}

function groupCues(cues: ReaderCue[]) {
  const groups: Array<{ paragraph: number; cues: ReaderCue[] }> = [];
  for (const cue of cues) {
    const paragraph = Number.isInteger(cue.p) ? cue.p! : 0;
    const last = groups[groups.length - 1];
    if (last && last.paragraph === paragraph) last.cues.push(cue);
    else groups.push({ paragraph, cues: [cue] });
  }
  return groups;
}

export function ReaderContent({
  unit,
  cues,
  page,
  pages,
  pageIndex,
  paged,
  bilingual,
  marksOn,
  marksFor,
  highlights,
  dictionary,
  source,
  selected,
  savedSentences,
  connectedSpeechOn,
  connectedSpeechData,
  connectedSpeechPayload,
  paperRef,
  measureRef,
  onSelect,
  onWord,
  onNote,
  onHighlight,
  onLesson,
  onSpeak,
  onCopy,
  onToggleSentence,
  onConnectedSpeech,
  onRule,
  onLayoutChange,
  onPage,
  onPrevious,
  onNext,
  onImage,
  onComplete,
  onSummary,
  completed,
}: Props) {
  const visible = paged ? page?.cues || [] : cues;
  const highlightsByCue = useMemo(() => {
    const map = new Map<number, ReaderHighlight[]>();
    for (const item of highlights) map.set(item.cueIndex, [...(map.get(item.cueIndex) || []), item]);
    return map;
  }, [highlights]);
  const groups = groupCues(visible);
  const cover = unit.cover || unit.classicBook?.cover;
  const progress = cues.length && page ? Math.round(((page.end + 1) / cues.length) * 100) : 100;
  const images = paged ? page?.images || [] : unit.images || [];
  const measuredImages = unit.images || [];
  const lastCueByParagraph = new Map<number, number>();
  for (const cue of cues) lastCueByParagraph.set(Number.isInteger(cue.p) ? cue.p! : 0, cue.i);
  const maxParagraph = Math.max(0, ...lastCueByParagraph.keys());
  const imagesFor = (paragraph: number) => images.filter(image => (
    Math.max(0, Math.min(Number(image.after_paragraph) || 0, maxParagraph)) === paragraph
  ));

  return <div className="reader-stage">
  <article className={`reader-paper${paged ? " is-paged" : ""}`} ref={paperRef as RefObject<HTMLElement>} aria-label="文章正文">
    {cover && <figure className="reader-cover"><img src={cover} alt="" onError={event => { (event.currentTarget.parentElement as HTMLElement).hidden = true; }} /></figure>}
    <div className="reader-body">
      {!cues.length && <p className="reader-empty">{unit.content_status === "enriched" ? "这篇文章还没有可阅读的正文。" : "正在准备正文…"}</p>}
      {groups.map(group => <div className="reader-paragraph" key={`${group.paragraph}-${group.cues[0].i}`}>
        {group.cues.map(cue => <ReaderSentence
          key={cue.i}
          cue={cue}
          marks={marksOn ? marksFor(cue) : []}
          highlights={highlightsByCue.get(cue.i) || []}
          dictionary={dictionary}
          source={source}
          selected={selected === cue.i}
          sentenceSaved={savedSentences.has(cue.text)}
          showTranslation={bilingual}
          showConnectedSpeech={connectedSpeechOn}
          connectedSpeechData={connectedSpeechData[cue.i]}
          connectedSpeechPayload={connectedSpeechPayload}
          onSelect={onSelect}
          onWord={onWord}
          onNote={onNote}
          onHighlight={onHighlight}
          onLesson={onLesson}
          onSpeak={onSpeak}
          onCopy={onCopy}
          onToggleSentence={onToggleSentence}
          onConnectedSpeech={onConnectedSpeech}
          onRule={onRule}
          onLayoutChange={onLayoutChange}
        />)}
        {group.cues[group.cues.length - 1].i === lastCueByParagraph.get(group.paragraph) && imagesFor(group.paragraph).map((image, index) => <figure className="reader-figure" key={`${group.paragraph}-${index}`}>
          <button type="button" className="reader-figure-open" onClick={() => onImage(image)} aria-label="查看大图">
            <img src={imageSource(image)} alt={image.caption || ""} loading="lazy" />
          </button>
          {image.caption && <figcaption>{image.caption}</figcaption>}
        </figure>)}
      </div>)}
      {!paged && !visible.length && unit.content_status === "meta_only" && <p className="reader-status" role="status">正文还在后台获取，完成后会自动显示。</p>}
    </div>
    {paged && page && <nav className="reader-pager" aria-label="书页翻页">
      <button type="button" className="reader-pager-btn" onClick={onPrevious} disabled={pageIndex <= 0} aria-label="上一页">‹</button>
      <label className="reader-page-select">第 <select value={pageIndex} onChange={event => onPage(Number(event.target.value))} aria-label="选择页码">{pages.map((item, index) => <option key={item.start} value={index}>{index + 1}</option>)}</select> / {pages.length} 页</label>
      <span className="reader-page-progress">{progress}%</span>
      <button type="button" className="reader-pager-btn" onClick={onNext} disabled={pageIndex >= pages.length - 1} aria-label="下一页">›</button>
    </nav>}
    {paged && pageIndex >= pages.length - 1 && pages.length > 0 && <div className="reader-complete"><span>读完了这一章？</span><button type="button" disabled={completed} onClick={onComplete}>{completed ? "已标记已读" : "标记已读"}</button><button type="button" onClick={onSummary}>看小结</button></div>}
    {!paged && <div className="reader-complete"><span>读完了这篇文章？</span><button type="button" disabled={completed} onClick={onComplete}>{completed ? "已标记已读" : "标记已读"}</button><button type="button" onClick={onSummary}>看小结</button></div>}
    {paged && <div className="reader-measure" aria-hidden="true" ref={measureRef as RefObject<HTMLDivElement>}>
      {cues.map(cue => <div className="reader-measure-cue" data-measure-cue={cue.i} key={`m-${cue.i}`}>
        <div className="reader-sentence-en">{cue.text}</div>
        {bilingual && cue.zh && <p className="reader-zh">{cue.zh}</p>}
      </div>)}
      {measuredImages.map((image, index) => <figure className="reader-figure reader-measure-image" data-measure-image={index} key={`mi-${index}`}>
        <img src={imageSource(image)} alt={image.caption || ""} onLoad={onLayoutChange} />
        {image.caption && <figcaption>{image.caption}</figcaption>}
      </figure>)}
    </div>}
  </article>
  {paged && <>
    <button type="button" className="reader-page-edge prev" onClick={onPrevious} disabled={pageIndex <= 0} aria-label="上一页" title="上一页（快捷键 ←）"><span aria-hidden="true">‹</span></button>
    <button type="button" className="reader-page-edge next" onClick={onNext} disabled={pageIndex >= pages.length - 1} aria-label="下一页" title="下一页（快捷键 →）"><span aria-hidden="true">›</span></button>
  </>}
  </div>;
}
