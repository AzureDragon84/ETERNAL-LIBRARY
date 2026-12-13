export type AppTheme = "paper" | "light" | "dark";

const KEY = "lncrawl.ui.theme";
const THEMES: readonly AppTheme[] = ["paper", "light", "dark"];

export const DEFAULT_THEME: AppTheme = "light";

export const THEME_LABELS: Record<AppTheme, string> = {
  light: "Light",
  paper: "Paper",
  dark: "Dark",
};

export const THEME_COLORS: Record<AppTheme, string> = {
  paper: "#f7f2e8",
  light: "#ffffff",
  dark: "#171614",
};

export function isAppTheme(value: unknown): value is AppTheme {
  return typeof value === "string" && (THEMES as readonly string[]).includes(value);
}

function readTheme(): AppTheme {
  if (typeof window === "undefined") return DEFAULT_THEME;
  try {
    const stored = window.localStorage.getItem(KEY);
    return isAppTheme(stored) ? stored : DEFAULT_THEME;
  } catch {
    return DEFAULT_THEME;
  }
}

export function applyTheme(theme: AppTheme): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = theme;
  root.style.colorScheme = theme === "dark" ? "dark" : "light";
  const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (meta) meta.content = THEME_COLORS[theme];
}

// One value for the whole app. Both toggles read this store, so the hidden one
// never shows a different mode.
let currentTheme = readTheme();
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) listener();
}

export function getTheme(): AppTheme {
  return currentTheme;
}

export function subscribeTheme(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function setTheme(theme: AppTheme): void {
  if (theme === currentTheme) return;
  currentTheme = theme;
  try {
    window.localStorage.setItem(KEY, theme);
  } catch {
    // Private mode: the in-memory choice still applies for this session.
  }
  applyTheme(theme);
  notify();
}

export function nextTheme(theme: AppTheme): AppTheme {
  return THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key !== KEY) return;
    const theme = isAppTheme(event.newValue) ? event.newValue : DEFAULT_THEME;
    if (theme === currentTheme) return;
    currentTheme = theme;
    applyTheme(theme);
    notify();
  });
}
