import { useCallback, useEffect, useRef } from "react";

import { readingPositionFor, saveReadingPosition } from "@/lib/readerPreferences";

function scrollFraction(): number {
  const max = document.documentElement.scrollHeight - window.innerHeight;
  if (max <= 0) return 0;
  return Math.min(1, Math.max(0, window.scrollY / max));
}

/**
 * Paints reading progress outside React state. A scroll frame must not render
 * the chapter list, so the bar, its aria value and the percentage label are
 * updated directly. Normal reading writes are debounced; navigation and
 * visibility events save before the current view can be replaced.
 */
export function useReadingProgress({
  chapterId,
  serial,
  ready,
  viewKey,
}: {
  chapterId: string | undefined;
  serial: number | null;
  ready: boolean;
  viewKey: string;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const fillRef = useRef<HTMLDivElement>(null);
  const valueRef = useRef<HTMLSpanElement>(null);
  const paintedPercent = useRef(-1);
  const restoredKey = useRef<string | null>(null);
  const fractions = useRef(new Map<string, number>());
  const activeChapterId = useRef(chapterId);
  const previousChapterId = useRef<string | undefined>(undefined);
  if (chapterId !== activeChapterId.current) {
    if (activeChapterId.current) previousChapterId.current = activeChapterId.current;
    activeChapterId.current = chapterId;
  }

  const paint = useCallback((fraction: number) => {
    const percent = Math.round(Math.min(1, Math.max(0, fraction)) * 100);
    if (percent === paintedPercent.current) return;
    paintedPercent.current = percent;
    rootRef.current?.setAttribute("aria-valuenow", String(percent));
    if (fillRef.current) fillRef.current.style.width = `${percent}%`;
    if (valueRef.current) valueRef.current.textContent = `${percent}%`;
  }, []);

  useEffect(() => {
    const saveHistorySnapshots = () => {
      for (const id of [previousChapterId.current, activeChapterId.current]) {
        if (!id) continue;
        const fraction = fractions.current.get(id);
        if (fraction !== undefined) saveReadingPosition(id, fraction);
      }
    };
    // Kept outside the per-chapter effect so it is still listening when a
    // history traversal renders the next view before `popstate` is handled.
    window.addEventListener("popstate", saveHistorySnapshots);
    return () => {
      window.removeEventListener("popstate", saveHistorySnapshots);
    };
  }, []);

  useEffect(() => {
    // Unmount only: chapter changes keep the reader mounted, so this cannot
    // race a navigation's scroll reset. It covers Back from the reader to the
    // library when popstate has no mounted listener left to run.
    return () => {
      const id = activeChapterId.current;
      if (!id) return;
      const fraction = fractions.current.get(id);
      if (fraction !== undefined) saveReadingPosition(id, fraction);
    };
  }, []);

  useEffect(() => {
    paintedPercent.current = -1;
    restoredKey.current = null;
    paint(0);
    window.scrollTo(0, 0);
  }, [paint, serial]);

  useEffect(() => {
    if (!chapterId || !ready || !viewKey) return;
    if (restoredKey.current === viewKey) return;
    restoredKey.current = viewKey;

    const fraction = readingPositionFor(chapterId);
    fractions.current.set(chapterId, fraction);
    const max = document.documentElement.scrollHeight - window.innerHeight;
    window.scrollTo(0, Math.round(fraction * Math.max(max, 0)));
    paint(fraction);
  }, [chapterId, paint, ready, viewKey]);

  useEffect(() => {
    if (!chapterId || !ready || !viewKey) return;
    const id = chapterId;
    const key = viewKey;
    let frame = 0;
    let timer = 0;
    const isActive = () =>
      activeChapterId.current === id && restoredKey.current === key;

    const capture = () => {
      if (!isActive()) return;
      const fraction = scrollFraction();
      fractions.current.set(id, fraction);
      paint(fraction);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        // A navigation swaps the document before React re-renders; only the
        // still-active view may persist the position it measured.
        if (!isActive()) return;
        saveReadingPosition(id, fraction);
      }, 600);
    };
    const persistNow = () => {
      if (!isActive()) return;
      const fraction = scrollFraction();
      fractions.current.set(id, fraction);
      paint(fraction);
      window.clearTimeout(timer);
      timer = 0;
      saveReadingPosition(id, fraction);
    };
    const onScroll = () => {
      if (!isActive()) return;
      // Keep the history fallback's snapshot current even if the user leaves
      // before the next animation frame captures the final position.
      fractions.current.set(id, scrollFraction());
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(capture);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      if (["j", "k", "arrowleft", "arrowright"].includes(event.key.toLowerCase())) {
        persistNow();
      }
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === "hidden") persistNow();
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    document.addEventListener("click", persistNow, { capture: true, passive: true });
    window.addEventListener("keydown", onKeyDown, { capture: true });
    window.addEventListener("pagehide", persistNow);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.removeEventListener("scroll", onScroll);
      document.removeEventListener("click", persistNow, true);
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("pagehide", persistNow);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.cancelAnimationFrame(frame);
      window.clearTimeout(timer);
    };
  }, [chapterId, paint, ready, viewKey]);

  return { rootRef, fillRef, valueRef };
}
