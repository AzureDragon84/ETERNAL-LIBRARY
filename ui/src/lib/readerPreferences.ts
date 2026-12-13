export type ReaderTheme = "white" | "paper" | "sepia" | "night";
export type ReaderFont = "nunito" | "roboto" | "lora" | "lexend" | "dyslexic";
export type ReaderWidth = "narrow" | "normal" | "wide";
export type TermStyle = "semi-bold" | "bold" | "underline" | "italic";
export type ReaderVariant = "raw" | "text" | "summary";
export type ReaderSourceVariant = "auto" | ReaderVariant;

export type ReaderSettings = {
  theme: ReaderTheme;
  font: ReaderFont;
  fontSize: number;
  lineHeight: number;
  width: ReaderWidth;
  /** Master switch: wrap glossary terms in the prose at all. */
  glossary: boolean;
  /** Whether those terms get the rust colour and dotted rule. */
  termColors: boolean;
  termStyle: TermStyle;
};

export type ReaderSourcePreference = {
  variant: ReaderSourceVariant;
  profile: string;
};

type ReadingPosition = {
  fraction: number;
  updatedAt: number;
};

/** Self-hosted families; each stack falls back to the system at the same tone. */
export const READER_FONTS: Record<ReaderFont, { label: string; stack: string }> = {
  nunito: { label: "Nunito", stack: '"Nunito", ui-sans-serif, system-ui, sans-serif' },
  roboto: { label: "Roboto", stack: '"Roboto", ui-sans-serif, system-ui, sans-serif' },
  lora: { label: "Lora", stack: '"Lora", "Iowan Old Style", Georgia, serif' },
  lexend: { label: "Lexend", stack: '"Lexend", ui-sans-serif, system-ui, sans-serif' },
  dyslexic: {
    label: "Dyslexic",
    stack: '"OpenDyslexic", "Comic Sans MS", ui-sans-serif, sans-serif',
  },
};

export const TERM_STYLES: Array<{ value: TermStyle; label: string }> = [
  { value: "semi-bold", label: "Semi-Bold" },
  { value: "bold", label: "Bold" },
  { value: "underline", label: "Underline" },
  { value: "italic", label: "Italic" },
];

export const DEFAULT_READER_SETTINGS: ReaderSettings = {
  theme: "white",
  font: "lora",
  fontSize: 17,
  lineHeight: 1.85,
  width: "normal",
  glossary: true,
  termColors: true,
  termStyle: "semi-bold",
};

export const DEFAULT_SOURCE_PREFERENCE: ReaderSourcePreference = {
  variant: "auto",
  profile: "detailed",
};

export const READER_WIDTHS: Record<ReaderWidth, string> = {
  narrow: "42rem",
  normal: "48rem",
  wide: "58rem",
};

const SETTINGS_KEY = "lncrawl.ui.reader.settings";
const SOURCE_KEY = "lncrawl.ui.reader.source";
const POSITIONS_KEY = "lncrawl.ui.reader.positions";
const MAX_POSITIONS = 300;

const THEMES: readonly ReaderTheme[] = ["white", "paper", "sepia", "night"];
const FONTS: readonly ReaderFont[] = ["nunito", "roboto", "lora", "lexend", "dyslexic"];
const WIDTHS: readonly ReaderWidth[] = ["narrow", "normal", "wide"];
const TERM_STYLE_VALUES: readonly TermStyle[] = TERM_STYLES.map((style) => style.value);
const SOURCE_VARIANTS: readonly ReaderSourceVariant[] = ["auto", "raw", "text", "summary"];

function readStorage<T>(key: string): T | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: unknown): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Private modes and full storage quotas must not break reading.
  }
}

function oneOf<T extends string>(value: unknown, options: readonly T[], fallback: T): T {
  return typeof value === "string" && (options as readonly string[]).includes(value)
    ? (value as T)
    : fallback;
}

function bounded(value: unknown, min: number, max: number, fallback: number): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  return Math.min(max, Math.max(min, value));
}

export function loadReaderSettings(): ReaderSettings {
  const stored = readStorage<Partial<ReaderSettings>>(SETTINGS_KEY);
  if (!stored || typeof stored !== "object") return DEFAULT_READER_SETTINGS;
  // Before named families the reader stored `serif` / `sans`; keep the tone.
  const storedFont: unknown = stored.font;
  const font = storedFont === "serif" ? "lora" : storedFont === "sans" ? "nunito" : storedFont;
  return {
    theme: oneOf(stored.theme, THEMES, DEFAULT_READER_SETTINGS.theme),
    font: oneOf(font, FONTS, DEFAULT_READER_SETTINGS.font),
    fontSize: Math.round(bounded(stored.fontSize, 15, 24, DEFAULT_READER_SETTINGS.fontSize)),
    lineHeight:
      Math.round(bounded(stored.lineHeight, 1.4, 2.2, DEFAULT_READER_SETTINGS.lineHeight) * 100) / 100,
    width: oneOf(stored.width, WIDTHS, DEFAULT_READER_SETTINGS.width),
    glossary:
      typeof stored.glossary === "boolean"
        ? stored.glossary
        : DEFAULT_READER_SETTINGS.glossary,
    termColors:
      typeof stored.termColors === "boolean"
        ? stored.termColors
        : DEFAULT_READER_SETTINGS.termColors,
    termStyle: oneOf(stored.termStyle, TERM_STYLE_VALUES, DEFAULT_READER_SETTINGS.termStyle),
  };
}

export function saveReaderSettings(settings: ReaderSettings): void {
  writeStorage(SETTINGS_KEY, settings);
}

export function loadReaderSource(): ReaderSourcePreference {
  const stored = readStorage<Partial<ReaderSourcePreference>>(SOURCE_KEY);
  if (!stored || typeof stored !== "object") return DEFAULT_SOURCE_PREFERENCE;
  return {
    variant: oneOf(stored.variant, SOURCE_VARIANTS, DEFAULT_SOURCE_PREFERENCE.variant),
    profile:
      typeof stored.profile === "string" && stored.profile.trim()
        ? stored.profile.trim()
        : DEFAULT_SOURCE_PREFERENCE.profile,
  };
}

export function saveReaderSource(preference: ReaderSourcePreference): void {
  writeStorage(SOURCE_KEY, preference);
}

function loadPositions(): Record<string, ReadingPosition> {
  const stored = readStorage<Record<string, unknown>>(POSITIONS_KEY);
  if (!stored || typeof stored !== "object") return {};
  const positions: Record<string, ReadingPosition> = {};
  for (const [chapterId, value] of Object.entries(stored)) {
    if (!value || typeof value !== "object") continue;
    const row = value as Partial<ReadingPosition>;
    if (typeof row.fraction !== "number" || !Number.isFinite(row.fraction)) continue;
    positions[chapterId] = {
      fraction: Math.min(1, Math.max(0, row.fraction)),
      updatedAt: typeof row.updatedAt === "number" ? row.updatedAt : 0,
    };
  }
  return positions;
}

export function readingPositionFor(chapterId: string): number {
  if (!chapterId) return 0;
  return loadPositions()[chapterId]?.fraction ?? 0;
}

export function saveReadingPosition(chapterId: string, fraction: number): void {
  if (!chapterId || !Number.isFinite(fraction)) return;
  const positions = loadPositions();
  positions[chapterId] = {
    fraction: Math.min(1, Math.max(0, fraction)),
    updatedAt: Date.now(),
  };
  // Positions are a convenience, not a record: keep the most recent chapters.
  const recent = Object.entries(positions)
    .sort((left, right) => right[1].updatedAt - left[1].updatedAt)
    .slice(0, MAX_POSITIONS);
  writeStorage(POSITIONS_KEY, Object.fromEntries(recent));
}
