const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

const RELATIVE_UNITS: Array<[Intl.RelativeTimeFormatUnit, number]> = [
  ["year", 365 * 24 * 60 * 60 * 1000],
  ["month", 30 * 24 * 60 * 60 * 1000],
  ["week", 7 * 24 * 60 * 60 * 1000],
  ["day", 24 * 60 * 60 * 1000],
  ["hour", 60 * 60 * 1000],
  ["minute", 60 * 1000],
  ["second", 1000],
];

export function relativeTime(value?: number | null): string {
  if (!value) return "—";
  const delta = value - Date.now();
  const magnitude = Math.abs(delta);
  if (magnitude < 45_000) return delta < 0 ? "just now" : "in a moment";
  for (const [unit, size] of RELATIVE_UNITS) {
    if (magnitude >= size) return relative.format(Math.round(delta / size), unit);
  }
  return "just now";
}

export function formatDateTime(value?: number | null): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function formatFullDateTime(value?: number | null): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "medium",
  }).format(new Date(value));
}

export function formatDuration(value?: number | null): string {
  if (value == null || value < 0) return "—";
  if (value < 1000) return "<1s";
  const seconds = Math.round(value / 1000);
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

export function formatEta(value: number): string {
  if (value <= 0) return "finishing";
  if (value < 60_000) return "<1m left";
  const minutes = Math.ceil(value / 60_000);
  if (minutes < 60) return `~${minutes}m left`;
  const hours = Math.floor(minutes / 60);
  return `~${hours}h ${minutes % 60}m left`;
}

export function formatCount(value: number): string {
  return new Intl.NumberFormat().format(value);
}

export function formatTokens(value?: number | null): string {
  const number = Number(value || 0);
  if (number >= 1_000_000) return `${(number / 1_000_000).toFixed(1)}M`;
  if (number >= 1_000) return `${(number / 1_000).toFixed(1)}k`;
  return formatCount(number);
}

export function fileSize(bytes?: number | null): string {
  if (bytes == null || bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
