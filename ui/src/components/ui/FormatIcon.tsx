import { cn } from "@/lib/cn";

/**
 * One glyph per family of downloadable artifact. Kept as hand-drawn 24×24
 * strokes so the shapes stay legible at 16px and inherit `currentColor`.
 * A preview sheet of these lives in `public/format-icons.svg`.
 */
export type FormatFamily = "book" | "text" | "json" | "audio" | "captions" | "file";

// Only the formats this codebase can write: the enum has six members, and the
// Calibre-only ebook formats went with that backend. Anything else falls back
// to the generic file glyph.
const BOOK = new Set(["epub"]);

export function formatFamily(format: string | null | undefined): FormatFamily {
  const key = (format ?? "").toLowerCase();
  if (BOOK.has(key)) return "book";
  if (key === "text" || key === "txt") return "text";
  if (key === "json") return "json";
  if (key === "mp3" || key === "audio") return "audio";
  if (key === "srt" || key === "vtt") return "captions";
  return "file";
}

export function formatLabel(format: string | null | undefined): string {
  const key = (format ?? "").toLowerCase();
  return key === "text" ? "TXT" : key.toUpperCase() || "FILE";
}

export function FormatIcon({
  format,
  className,
}: {
  format: string | null | undefined;
  className?: string;
}) {
  const family = formatFamily(format);
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={cn("size-4", className)}
    >
      {/* Closed book with a ribbon: the queue already uses an open book for
          "open the novel", so the file glyph has to read differently. */}
      {family === "book" ? (
        <>
          <path d="M19 3H7.5A2.5 2.5 0 0 0 5 5.5v13A2.5 2.5 0 0 0 7.5 21H19Z" />
          <path d="M11 3v6l2-1.4 2 1.4V3" />
        </>
      ) : null}
      {family === "text" ? (
        <>
          <path d="M14 3.5H7.5A1.5 1.5 0 0 0 6 5v14a1.5 1.5 0 0 0 1.5 1.5h9A1.5 1.5 0 0 0 18 19V7.5Z" />
          <path d="M14 3.5V7.5H18" />
          <path d="M9 8.5h3M9 12h6M9 15.5h6" />
        </>
      ) : null}
      {family === "json" ? (
        <>
          <path d="M10 4.5c-2 0-2.5 1-2.5 3v1.5c0 1.5-.7 2.3-2 2.5 1.3.2 2 1 2 2.5V16c0 2 .5 3 2.5 3" />
          <path d="M14 4.5c2 0 2.5 1 2.5 3v1.5c0 1.5.7 2.3 2 2.5-1.3.2-2 1-2 2.5V16c0 2-.5 3-2.5 3" />
        </>
      ) : null}
      {family === "audio" ? (
        <>
          <path d="M4 10v4M8 7v10M12 4.5v15M16 7v10M20 10v4" />
        </>
      ) : null}
      {family === "captions" ? (
        <>
          <rect x="3" y="6" width="18" height="12" rx="2.5" />
          <path d="M7 12h4M13 12h4M7 15h10" />
        </>
      ) : null}
      {family === "file" ? (
        <>
          <path d="M14 3.5H7.5A1.5 1.5 0 0 0 6 5v14a1.5 1.5 0 0 0 1.5 1.5h9A1.5 1.5 0 0 0 18 19V7.5Z" />
          <path d="M14 3.5V7.5H18" />
          <path d="M12 10.5v6M9.5 14l2.5 2.5 2.5-2.5" />
        </>
      ) : null}
    </svg>
  );
}
