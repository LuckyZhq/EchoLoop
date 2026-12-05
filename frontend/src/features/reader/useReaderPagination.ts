import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ReaderCue, ReaderImage, ReaderPage } from "./types";

interface Options {
  cues: ReaderCue[];
  images: ReaderImage[];
  paged: boolean;
  bilingual: boolean;
  textSize: number;
  paperRef: React.RefObject<HTMLElement | null>;
  measureRef: React.RefObject<HTMLElement | null>;
}

function paragraphKey(cue: ReaderCue) {
  return Number.isInteger(cue.p) ? cue.p! : 0;
}

export function useReaderPagination({
  cues,
  images,
  paged,
  bilingual,
  textSize,
  paperRef,
  measureRef,
}: Options) {
  const [pages, setPages] = useState<ReaderPage[]>([]);
  const [pageIndex, setPageIndex] = useState(0);
  const pageCue = useRef(0);

  const repaginate = useCallback(() => {
    if (!cues.length) {
      setPages([]);
      setPageIndex(0);
      return;
    }
    if (!paged) {
      const next = [{ index: 0, start: cues[0].i, end: cues[cues.length - 1].i, cues, images, paragraphIndexes: [...new Set(cues.map(paragraphKey))] }];
      setPages(next);
      setPageIndex(0);
      return;
    }
    const paper = paperRef.current;
    const measure = measureRef.current;
    if (!paper || !measure) return;

    const heights = new Map<number, number>();
    for (const node of measure.querySelectorAll<HTMLElement>("[data-measure-cue]")) {
      heights.set(Number(node.dataset.measureCue), node.getBoundingClientRect().height);
    }
    const imageHeights = new Map<number, number>();
    for (const node of measure.querySelectorAll<HTMLElement>("[data-measure-image]")) {
      imageHeights.set(Number(node.dataset.measureImage), node.getBoundingClientRect().height);
    }

    const style = getComputedStyle(paper);
    const padding = (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
    const pager = paper.querySelector<HTMLElement>(".reader-pager");
    const reserved = padding + (pager?.getBoundingClientRect().height || 0) + 12;
    const budget = Math.max(260, paper.clientHeight - reserved);
    const gap = 14;

    const groups = new Map<number, ReaderCue[]>();
    for (const cue of cues) {
      const key = paragraphKey(cue);
      groups.set(key, [...(groups.get(key) || []), cue]);
    }
    const maxParagraph = Math.max(0, ...groups.keys());
    const imagesByParagraph = new Map<number, Array<{ image: ReaderImage; height: number }>>();
    images.forEach((image, index) => {
      const paragraph = Math.max(0, Math.min(Number(image.after_paragraph) || 0, maxParagraph));
      imagesByParagraph.set(paragraph, [...(imagesByParagraph.get(paragraph) || []), { image, height: imageHeights.get(index) || 0 }]);
    });

    const nextPages: ReaderPage[] = [];
    let current: ReaderCue[] = [];
    let currentImages: ReaderImage[] = [];
    let currentParagraphs = new Set<number>();
    let used = 0;
    let lastParagraph = -1;

    const commit = () => {
      if (!current.length) return;
      nextPages.push({
        index: nextPages.length,
        start: current[0].i,
        end: current[current.length - 1].i,
        cues: current,
        images: currentImages,
        paragraphIndexes: [...currentParagraphs],
      });
      current = [];
      currentImages = [];
      currentParagraphs = new Set();
      used = 0;
      lastParagraph = -1;
    };

    for (const [paragraph, group] of [...groups.entries()].sort((a, b) => a[0] - b[0])) {
      const groupHeight = group.reduce((sum, cue, index) => sum + (heights.get(cue.i) || 58) + (index ? gap : 0), 0);
      const paragraphImages = imagesByParagraph.get(paragraph) || [];
      const imagesHeight = paragraphImages.reduce((sum, item) => sum + item.height, 0);
      const gapBefore = current.length && paragraph !== lastParagraph ? gap : 0;
      if (used + gapBefore + groupHeight + imagesHeight <= budget) {
        current.push(...group);
        currentImages.push(...paragraphImages.map(item => item.image));
        group.forEach(cue => currentParagraphs.add(paragraphKey(cue)));
        used += gapBefore + groupHeight + imagesHeight;
        lastParagraph = paragraph;
        continue;
      }
      commit();
      if (groupHeight + imagesHeight <= budget) {
        current.push(...group);
        currentImages.push(...paragraphImages.map(item => item.image));
        group.forEach(cue => currentParagraphs.add(paragraphKey(cue)));
        used = groupHeight + imagesHeight;
        lastParagraph = paragraph;
        continue;
      }
      for (const cue of group) {
        const height = heights.get(cue.i) || 58;
        const addGap = current.length ? gap : 0;
        const imageHeight = cue === group[group.length - 1] ? imagesHeight : 0;
        if (current.length && used + addGap + height + imageHeight > budget) commit();
        current.push(cue);
        currentParagraphs.add(paragraphKey(cue));
        used += (current.length > 1 ? gap : 0) + height;
        lastParagraph = paragraph;
      }
      currentImages.push(...paragraphImages.map(item => item.image));
      used += imagesHeight;
      commit();
    }
    commit();

    const target = pageCue.current;
    const found = nextPages.findIndex(page => target >= page.start && target <= page.end);
    setPages(nextPages);
    setPageIndex(current => found >= 0 ? found : Math.min(current, Math.max(0, nextPages.length - 1)));
  }, [bilingual, cues, images, paged, paperRef, measureRef, textSize]);

  useLayoutEffect(() => {
    repaginate();
  }, [repaginate]);

  useEffect(() => {
    if (!paged) return;
    const paper = paperRef.current;
    if (!paper || typeof ResizeObserver !== "function") return;
    let timer = 0;
    const observer = new ResizeObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(repaginate, 120);
    });
    observer.observe(paper);
    void document.fonts?.ready.then(() => repaginate());
    return () => {
      window.clearTimeout(timer);
      observer.disconnect();
    };
  }, [paged, repaginate, paperRef]);

  const goToPage = useCallback((next: number) => {
    if (!pages.length) return;
    const index = Math.max(0, Math.min(pages.length - 1, next));
    setPageIndex(index);
    pageCue.current = pages[index].start;
    paperRef.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [pages, paperRef]);

  const goToCue = useCallback((cueIndex: number) => {
    const index = pages.findIndex(page => cueIndex >= page.start && cueIndex <= page.end);
    if (index >= 0) {
      setPageIndex(index);
      pageCue.current = cueIndex;
    }
  }, [pages]);

  const anchor = useCallback((cueIndex: number) => {
    if (!cues.length) return;
    pageCue.current = Math.max(cues[0].i, Math.min(cues[cues.length - 1].i, cueIndex));
  }, [cues]);

  const page = pages[pageIndex] || null;
  return {
    pages,
    page,
    pageIndex,
    setPageIndex,
    goToPage,
    goToCue,
    anchor,
    next: () => goToPage(pageIndex + 1),
    previous: () => goToPage(pageIndex - 1),
    repaginate,
  };
}
