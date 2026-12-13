import { FileText, Moon, Sun, type LucideIcon } from "lucide-react";
import { useSyncExternalStore } from "react";

import { cn } from "@/lib/cn";
import {
  DEFAULT_THEME,
  THEME_LABELS,
  getTheme,
  nextTheme,
  setTheme,
  subscribeTheme,
  type AppTheme,
} from "@/lib/theme";

const THEME_ICONS: Record<AppTheme, LucideIcon> = {
  light: Sun,
  paper: FileText,
  dark: Moon,
};

const THEME_ORDER: readonly AppTheme[] = ["light", "paper", "dark"];

function getServerTheme(): AppTheme {
  return DEFAULT_THEME;
}

export function ThemeToggle({ collapsed = false }: { collapsed?: boolean }) {
  const theme = useSyncExternalStore(subscribeTheme, getTheme, getServerTheme);

  if (collapsed) {
    const Icon = THEME_ICONS[theme];
    const next = nextTheme(theme);
    return (
      <button
        type="button"
        onClick={() => setTheme(next)}
        aria-label={`Theme: ${THEME_LABELS[theme]}. Switch to ${THEME_LABELS[next]}.`}
        title={`Theme: ${THEME_LABELS[theme]}`}
        className="rounded-md p-2 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
      >
        <Icon className="size-4" aria-hidden="true" />
      </button>
    );
  }

  return (
    <div
      role="group"
      aria-label="Theme"
      className="grid grid-cols-3 gap-0.5 rounded-md border border-line/70 bg-paper p-0.5"
    >
      {THEME_ORDER.map((value) => {
        const Icon = THEME_ICONS[value];
        const active = value === theme;
        return (
          <button
            key={value}
            type="button"
            onClick={() => setTheme(value)}
            aria-pressed={active}
            aria-label={THEME_LABELS[value]}
            title={THEME_LABELS[value]}
            className={cn(
              "inline-flex items-center justify-center gap-1.5 rounded-[5px] px-2 py-1.5 text-[11px] font-medium transition-colors",
              active
                ? "bg-ink text-paper-soft"
                : "text-ink-faint hover:bg-paper-deep hover:text-ink",
            )}
          >
            <Icon className="size-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">{THEME_LABELS[value]}</span>
          </button>
        );
      })}
    </div>
  );
}
