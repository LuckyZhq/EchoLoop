import { useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";

interface WordPopoverProps {
  anchor: HTMLElement;
  onClose: () => void;
  children: ReactNode;
  inline?: boolean;
}

export function WordPopover({ anchor, onClose, children, inline = false }: WordPopoverProps) {
  const box = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const place = () => {
      const rect = anchor.getBoundingClientRect();
      const width = element.offsetWidth || 330;
      const height = element.offsetHeight || 220;
      const margin = 12;
      const below = window.innerHeight - rect.bottom - margin;
      const above = rect.top - margin;
      let top = below < Math.min(height, 260) && above > below ? rect.top - height - 8 : rect.bottom + 8;
      top = Math.max(margin, Math.min(top, window.innerHeight - height - margin));
      const left = Math.max(margin, Math.min(rect.left, window.innerWidth - width - margin));
      const parent = inline ? element.offsetParent?.getBoundingClientRect() : null;
      element.style.left = `${left - (parent?.left || 0)}px`;
      element.style.top = `${top - (parent?.top || 0)}px`;
    };
    place();
    const observer = new ResizeObserver(place);
    observer.observe(element);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [anchor, inline]);

  useEffect(() => {
    const closeOnPointer = (event: PointerEvent) => {
      const target = event.target as Node;
      if (box.current?.contains(target) || anchor.contains(target)) return;
      onClose();
    };
    const closeOnKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      onClose();
      if (anchor.isConnected) anchor.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", closeOnPointer);
    document.addEventListener("keydown", closeOnKey, true);
    return () => {
      document.removeEventListener("pointerdown", closeOnPointer);
      document.removeEventListener("keydown", closeOnKey, true);
    };
  }, [anchor, onClose]);

  const content = <div className={inline ? "word-popover is-inline" : "word-popover"} ref={box} data-testid="word-popover">{children}</div>;
  return inline ? content : createPortal(content, document.body);
}
