import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Select";
import { cn } from "@/lib/cn";
import {
  DEFAULT_READER_SETTINGS,
  READER_FONTS,
  TERM_STYLES,
  type ReaderFont,
  type ReaderSettings,
  type ReaderTheme,
  type ReaderWidth,
} from "@/lib/readerPreferences";

const THEMES: Array<{ value: ReaderTheme; label: string }> = [
  { value: "white", label: "White" },
  { value: "paper", label: "Paper" },
  { value: "sepia", label: "Sepia" },
  { value: "night", label: "Night" },
];

const FONTS: Array<{ value: ReaderFont; label: string }> = (
  Object.keys(READER_FONTS) as ReaderFont[]
).map((value) => ({ value, label: READER_FONTS[value].label }));

const WIDTHS: Array<{ value: ReaderWidth; label: string }> = [
  { value: "narrow", label: "Narrow" },
  { value: "normal", label: "Normal" },
  { value: "wide", label: "Wide" },
];

function clampSize(value: number): number {
  return Math.min(24, Math.max(15, Math.round(value)));
}

function clampHeight(value: number): number {
  return Math.round(Math.min(2.2, Math.max(1.4, value)) * 10) / 10;
}

function Segmented<T extends string>({
  label,
  hint,
  value,
  options,
  columns,
  onChange,
}: {
  label: string;
  hint?: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  columns: string;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset>
      <legend className="flex w-full items-baseline justify-between gap-2 text-xs font-medium tracking-wide text-ink-soft">
        <span>{label}</span>
        {hint ? <span className="font-mono text-[10px] text-ink-faint">{hint}</span> : null}
      </legend>
      <div className={cn("mt-2 grid overflow-hidden rounded-md border border-line", columns)}>
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
            className={cn(
              "h-8 truncate border-l border-line px-1 text-[11px] transition-colors first:border-l-0",
              value === option.value
                ? "bg-sage-soft font-medium text-ink"
                : "bg-paper text-ink-soft hover:bg-paper-deep hover:text-ink",
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function Stepper({
  label,
  hint,
  center,
  decreaseLabel = "−",
  increaseLabel = "+",
  onDecrease,
  onIncrease,
  onCenter,
}: {
  label: string;
  hint?: string;
  center: string;
  decreaseLabel?: string;
  increaseLabel?: string;
  onDecrease: () => void;
  onIncrease: () => void;
  onCenter?: () => void;
}) {
  const step =
    "h-8 bg-paper text-xs text-ink-soft transition-colors hover:bg-paper-deep hover:text-ink";
  return (
    <div>
      <p className="flex items-baseline justify-between gap-2 text-xs font-medium tracking-wide text-ink-soft">
        <span>{label}</span>
        {hint ? <span className="font-mono text-[10px] text-ink-faint">{hint}</span> : null}
      </p>
      <div className="mt-2 grid grid-cols-[1fr_auto_1fr] overflow-hidden rounded-md border border-line">
        <button type="button" aria-label={`Decrease ${label}`} onClick={onDecrease} className={step}>
          {decreaseLabel}
        </button>
        {onCenter ? (
          <button
            type="button"
            onClick={onCenter}
            className="h-8 border-x border-line bg-sage-soft px-3 text-[11px] text-ink transition-colors hover:bg-paper-deep"
          >
            {center}
          </button>
        ) : (
          <span className="flex h-8 items-center justify-center border-x border-line bg-sage-soft px-3 font-mono text-[11px] text-ink">
            {center}
          </span>
        )}
        <button type="button" aria-label={`Increase ${label}`} onClick={onIncrease} className={step}>
          {increaseLabel}
        </button>
      </div>
    </div>
  );
}

export function DisplaySettings({
  settings,
  onChange,
}: {
  settings: ReaderSettings;
  onChange: (settings: ReaderSettings) => void;
}) {
  function update(patch: Partial<ReaderSettings>) {
    onChange({ ...settings, ...patch });
  }

  return (
    <div className="space-y-5">
      <Segmented
        label="Theme"
        value={settings.theme}
        options={THEMES}
        columns="grid-cols-4"
        onChange={(theme) => update({ theme })}
      />
      <Segmented
        label="Font"
        value={settings.font}
        options={FONTS}
        columns="grid-cols-5"
        onChange={(font) => update({ font })}
      />
      <Stepper
        label="Font size"
        center={`${settings.fontSize}px`}
        decreaseLabel="A−"
        increaseLabel="A+"
        onDecrease={() => update({ fontSize: clampSize(settings.fontSize - 1) })}
        onIncrease={() => update({ fontSize: clampSize(settings.fontSize + 1) })}
      />
      <Stepper
        label="Line height"
        hint={settings.lineHeight.toFixed(2)}
        center="Default"
        decreaseLabel="Height −"
        increaseLabel="Height +"
        onDecrease={() => update({ lineHeight: clampHeight(settings.lineHeight - 0.1) })}
        onIncrease={() => update({ lineHeight: clampHeight(settings.lineHeight + 0.1) })}
        onCenter={() => update({ lineHeight: DEFAULT_READER_SETTINGS.lineHeight })}
      />
      <Select
        label="Width"
        value={settings.width}
        onChange={(event) => update({ width: event.target.value as ReaderWidth })}
      >
        {WIDTHS.map((width) => (
          <option key={width.value} value={width.value}>
            {width.label}
          </option>
        ))}
      </Select>

      <label className="flex items-start gap-2.5 rounded-md border border-line/80 bg-paper px-3 py-2.5 text-xs leading-relaxed text-ink-soft">
        <input
          type="checkbox"
          checked={settings.glossary}
          onChange={(event) => update({ glossary: event.target.checked })}
          className="mt-0.5 size-4 accent-rust"
        />
        Highlight glossary terms in the prose
      </label>
      <Segmented
        label="Term colors"
        value={settings.termColors ? "enabled" : "disabled"}
        options={[
          { value: "enabled", label: "Enabled" },
          { value: "disabled", label: "Disabled" },
        ]}
        columns="grid-cols-2"
        onChange={(value) => update({ termColors: value === "enabled" })}
      />
      <Segmented
        label="Terms style"
        value={settings.termStyle}
        options={TERM_STYLES}
        columns="grid-cols-4"
        onChange={(termStyle) => update({ termStyle })}
      />

      <div className="flex items-center justify-between gap-2 border-t border-line/70 pt-3">
        <p className="text-[10px] text-ink-faint">Saved on this device.</p>
        <Button
          variant="quiet"
          className="h-8 px-2 text-[11px]"
          onClick={() => onChange(DEFAULT_READER_SETTINGS)}
        >
          Reset display
        </Button>
      </div>

      <p className="text-[11px] leading-relaxed text-ink-faint">
        Keys: <kbd>j</kbd> / <kbd>k</kbd> or <kbd>←</kbd> / <kbd>→</kbd> change chapters,{" "}
        <kbd>t</kbd> opens contents, <kbd>s</kbd> opens summaries, and <kbd>Esc</kbd> closes a
        drawer.
      </p>
    </div>
  );
}
