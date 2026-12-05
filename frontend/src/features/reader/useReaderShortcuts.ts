import { useEffect } from "react";

export function useReaderShortcuts({
  onPrevious,
  onNext,
  onMarks,
  onBilingual,
  onConnectedSpeech,
  onClose,
  onLesson,
}: {
  onPrevious: () => void;
  onNext: () => void;
  onMarks: () => void;
  onBilingual: () => void;
  onConnectedSpeech: () => void;
  onClose: () => void;
  onLesson: () => void;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable=true]")) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "ArrowLeft" || event.key === "PageUp") {
        event.preventDefault();
        onPrevious();
      } else if (event.key === "ArrowRight" || event.key === "PageDown") {
        event.preventDefault();
        onNext();
      } else if (event.key.toLowerCase() === "m") {
        event.preventDefault();
        onMarks();
      } else if (event.key.toLowerCase() === "c") {
        event.preventDefault();
        onBilingual();
      } else if (event.key.toLowerCase() === "v") {
        event.preventDefault();
        onConnectedSpeech();
      } else if (event.key === "Escape") {
        onClose();
      } else if (event.key.toLowerCase() === "e") {
        onLesson();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onBilingual, onClose, onConnectedSpeech, onLesson, onMarks, onNext, onPrevious]);
}
