import { Save, Undo2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useBlocker, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import {
  useAdminConfigs,
  useUpdateAdminConfigs,
  type ConfigProperty,
  type ConfigSection,
  type ConfigUpdateRequest,
} from "@/api/admin";
import { AdminGate } from "@/components/admin/AdminGate";
import { SourceRateLimitsPanel } from "@/components/settings/SourceRateLimitsPanel";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";

type DraftValue = string | boolean;
type Draft = Record<string, DraftValue>;

type ConfigGroupSpec = {
  title: string;
  description: string;
  keys: string[];
};

type ConfigGroup = Omit<ConfigGroupSpec, "keys"> & {
  properties: ConfigProperty[];
};

type SettingsTab = {
  key: string;
  label: string;
  detail: string;
  section?: ConfigSection;
};

// The API exposes each section as a flat list. The translator section is large
// enough that it needs headings; other sections keep their existing single grid.
const SECTION_GROUPS: Record<string, ConfigGroupSpec[]> = {
  translator: [
    {
      title: "Translation",
      description: "The master switch, translation model and output checks.",
      keys: [
        "enabled",
        "model",
        "censor",
        "min_len_ratio",
        "max_output_tokens",
        "request_timeout",
        "temperature",
      ],
    },
    {
      title: "Summaries",
      description: "The summary model, source text and request packing.",
      keys: [
        "summary_model",
        "summary_source",
        "summary_chapters_per_request",
        "summary_max_output_tokens",
        "request_token_budget",
      ],
    },
    {
      title: "Audio",
      description: "Narration voices and subtitle formatting.",
      keys: [
        "narration_voice",
        "narration_system_voice",
        "narration_rate",
        "narration_pitch",
        "narration_chunk_chars",
        "narration_concurrency",
        "srt_max_chars",
        "srt_line_chars",
        "srt_max_seconds",
        "srt_fill_gaps",
        "srt_brackets_on_system",
      ],
    },
    {
      title: "Limits",
      description: "Per-project quotas shared by every key in that project.",
      keys: [
        "rpm",
        "tpm",
        "rpd",
        "summary_rpm",
        "summary_tpm",
        "summary_rpd",
        "quota_rpm_factor",
        "quota_tpm_factor",
        "quota_rpd_factor",
      ],
    },
  ],
};

function groupProperties(section: ConfigSection): ConfigGroup[] {
  const specs = SECTION_GROUPS[section.key];
  if (!specs) {
    return [{ title: "", description: "", properties: section.properties }];
  }

  const byKey = new Map(section.properties.map((property) => [property.key, property]));
  const groupedKeys = new Set(specs.flatMap((spec) => spec.keys));
  const groups = specs
    .map(({ keys, ...spec }) => ({
      ...spec,
      properties: keys.flatMap((key) => {
        const property = byKey.get(key);
        return property ? [property] : [];
      }),
    }))
    .filter((group) => group.properties.length > 0);

  const remaining = section.properties.filter((property) => !groupedKeys.has(property.key));
  if (remaining.length > 0) {
    groups.push({
      title: "Other",
      description: "Settings that are not part of a group yet.",
      properties: remaining,
    });
  }
  return groups;
}

function initialValue(property: ConfigProperty): DraftValue {
  if (property.value_kind === "boolean") return Boolean(property.value);
  if (property.sensitive) return "";
  if (property.value_kind === "any") {
    return JSON.stringify(property.value ?? null, null, 2);
  }
  return property.value == null ? "" : String(property.value);
}

function initialDraft(section: ConfigSection): Draft {
  return Object.fromEntries(
    section.properties.map((property) => [property.key, initialValue(property)]),
  );
}

function isDirty(property: ConfigProperty, value: DraftValue | undefined): boolean {
  if (property.sensitive) return typeof value === "string" && value.length > 0;
  if (property.value_kind === "boolean") return Boolean(value) !== Boolean(property.value);
  return String(value ?? "") !== String(initialValue(property));
}

function parseValue(property: ConfigProperty, value: DraftValue): unknown {
  if (property.value_kind === "boolean") return Boolean(value);
  const text = String(value);
  if (property.value_kind === "number") {
    const number = Number(text.trim());
    if (!text.trim() || !Number.isFinite(number)) {
      throw new Error(`${property.display_name} must be a number.`);
    }
    return number;
  }
  if (property.value_kind === "any") {
    try {
      return JSON.parse(text);
    } catch {
      throw new Error(`${property.display_name} must be valid JSON.`);
    }
  }
  return text;
}

function ConfigField({
  property,
  value,
  disabled,
  onChange,
}: {
  property: ConfigProperty;
  value: DraftValue;
  disabled: boolean;
  onChange: (value: DraftValue) => void;
}) {
  const inputClass =
    "w-full rounded-md border border-line bg-paper-soft px-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20 disabled:cursor-not-allowed disabled:opacity-60";

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <label
          htmlFor={`config-${property.key}`}
          className="text-sm font-medium text-ink"
        >
          {property.display_name}
        </label>
        {property.sensitive ? (
          <span className="rounded-full border border-rust/25 bg-rust/5 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-rust-deep">
            secret
          </span>
        ) : null}
      </div>

      {property.value_kind === "boolean" ? (
        <label className="flex h-10 w-fit cursor-pointer items-center gap-2 rounded-md border border-line bg-paper-soft px-3 text-sm text-ink-soft">
          <input
            id={`config-${property.key}`}
            type="checkbox"
            className="size-4 accent-rust"
            checked={Boolean(value)}
            disabled={disabled}
            onChange={(event) => onChange(event.target.checked)}
          />
          {Boolean(value) ? "Enabled" : "Disabled"}
        </label>
      ) : property.value_kind === "any" ? (
        <textarea
          id={`config-${property.key}`}
          aria-label={property.display_name}
          rows={4}
          value={String(value)}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
          className={`${inputClass} min-h-24 resize-y py-2.5 font-mono text-xs leading-relaxed`}
          spellCheck={false}
        />
      ) : (
        <input
          id={`config-${property.key}`}
          aria-label={property.display_name}
          type={
            property.sensitive
              ? "password"
              : property.value_kind === "number"
                ? "number"
                : "text"
          }
          step={property.value_kind === "number" ? "any" : undefined}
          value={String(value)}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
          placeholder={property.sensitive ? "Unchanged — enter a new value" : undefined}
          autoComplete="off"
          spellCheck={false}
          className={`${inputClass} h-10 ${property.sensitive ? "font-mono" : ""}`}
        />
      )}

      {property.description ? (
        <p className="text-xs leading-relaxed text-ink-faint">{property.description}</p>
      ) : null}
      {property.sensitive ? (
        <p className="text-[11px] text-ink-faint">
          The current value is masked. Leave this blank to keep it.
        </p>
      ) : null}
    </div>
  );
}

function ConfigSectionPanel({ section }: { section: ConfigSection }) {
  const updateConfigs = useUpdateAdminConfigs();
  const [draft, setDraft] = useState<Draft>(() => initialDraft(section));
  const [formError, setFormError] = useState<string | null>(null);
  const groups = groupProperties(section);

  const dirtyProperties = section.properties.filter((property) =>
    isDirty(property, draft[property.key]),
  );
  const dirtyCount = dirtyProperties.length;
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirtyCount > 0 &&
      (currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search ||
        currentLocation.hash !== nextLocation.hash),
  );

  useEffect(() => {
    if (blocker.state !== "blocked") return;
    if (window.confirm("Discard unsaved changes in this section?")) blocker.proceed();
    else blocker.reset();
  }, [blocker]);

  useEffect(() => {
    if (dirtyCount === 0) return;

    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };

    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [dirtyCount]);

  function setValue(key: string, value: DraftValue) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  function save() {
    setFormError(null);
    let changes: ConfigUpdateRequest[];
    try {
      changes = dirtyProperties
        .filter((property) => !property.sensitive || Boolean(draft[property.key]))
        .map((property) => ({
          section: section.key,
          key: property.key,
          value: parseValue(property, draft[property.key]),
        }));
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : "Check the edited values.");
      return;
    }
    if (changes.length === 0) return;

    updateConfigs.mutate(changes, {
      onSuccess: () => {
        setDraft((current) => {
          const next = { ...current };
          for (const property of section.properties) {
            if (property.sensitive) next[property.key] = "";
          }
          return next;
        });
        toast.success(`${section.display_name} saved`);
      },
      onError: (cause) => {
        const message = errorText(cause, "Could not save these settings.");
        setFormError(message);
        toast.error(message);
      },
    });
  }

  return (
    <section className="min-w-0 rounded-lg border border-line bg-paper-soft/70">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line px-5 py-5">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
            {section.key}
          </p>
          <h2 className="mt-1 font-serif text-2xl tracking-tight">{section.display_name}</h2>
          {section.description ? (
            <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft">
              {section.description}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-ink-faint">
            {dirtyCount > 0 ? `${formatCount(dirtyCount)} unsaved` : "No changes"}
          </span>
          <Button
            variant="quiet"
            className="h-9 px-3 text-xs"
            onClick={() => {
              setDraft(initialDraft(section));
              setFormError(null);
            }}
            disabled={dirtyCount === 0 || updateConfigs.isPending}
          >
            <Undo2 className="size-3.5" aria-hidden="true" />
            Reset
          </Button>
          <Button
            className="h-9 text-xs"
            onClick={save}
            disabled={dirtyCount === 0 || updateConfigs.isPending}
          >
            {updateConfigs.isPending ? (
              <Spinner />
            ) : (
              <Save className="size-3.5" aria-hidden="true" />
            )}
            Save changes
          </Button>
        </div>
      </header>

      {formError ? (
        <p
          role="alert"
          className="mx-5 mt-4 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
        >
          {formError}
        </p>
      ) : null}

      <div className="space-y-8 px-5 py-6">
        {groups.map((group) => (
          <div
            key={group.title || "fields"}
            role={group.title ? "group" : undefined}
            aria-label={group.title || undefined}
          >
            {group.title ? (
              <div className="mb-5 border-b border-line pb-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-[11px] font-semibold uppercase tracking-[0.16em] text-rust-deep">
                    {group.title}
                  </h3>
                  <span className="text-[11px] text-ink-faint">
                    {formatCount(group.properties.length)} fields
                  </span>
                </div>
                {group.description ? (
                  <p className="mt-1.5 max-w-2xl text-xs leading-relaxed text-ink-soft">
                    {group.description}
                  </p>
                ) : null}
              </div>
            ) : null}
            <div className="grid gap-6 md:grid-cols-2">
              {group.properties.map((property) => (
                <ConfigField
                  key={property.key}
                  property={property}
                  value={draft[property.key] ?? initialValue(property)}
                  disabled={updateConfigs.isPending}
                  onChange={(value) => setValue(property.key, value)}
                />
              ))}
            </div>
          </div>
        ))}
      </div>

      <footer className="border-t border-line px-5 py-3 text-[11px] text-ink-faint">
        Changes apply live. Crawler settings also reset the shared scraper state.
      </footer>
    </section>
  );
}

function AdminSettingsContent() {
  const sectionsQuery = useAdminConfigs();
  const [searchParams, setSearchParams] = useSearchParams();
  const sections = sectionsQuery.data ?? [];
  const totalProperties = sections.reduce(
    (total, section) => total + section.properties.length,
    0,
  );
  const tabs: SettingsTab[] = sections.map((section) => ({
    key: section.key,
    label: section.display_name,
    detail: `${formatCount(section.properties.length)} fields`,
    section,
  }));
  const rateLimitTab: SettingsTab = {
    key: "rate-limits",
    label: "Rate limits",
    detail: "per source",
  };
  const crawlerIndex = tabs.findIndex((tab) => tab.key === "crawler");
  tabs.splice(crawlerIndex >= 0 ? crawlerIndex + 1 : tabs.length, 0, rateLimitTab);

  const requested = searchParams.get("tab") ?? "";
  const active = tabs.find((tab) => tab.key === requested) ?? tabs[0];
  const tabKey = active?.key ?? "";
  const activeTabRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    // On a narrow screen the tab strip scrolls sideways; keep the chosen tab visible.
    // The tabs appear after the config query resolves, so `tabs.length` is a dependency.
    activeTabRef.current?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [tabKey, tabs.length]);

  function selectTab(key: string) {
    const next = new URLSearchParams(searchParams);
    next.set("tab", key);
    setSearchParams(next, { replace: true });
  }

  return (
    <div className="mx-auto max-w-7xl">
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight">
            Settings
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-soft">
            The server&apos;s live configuration, grouped by the section that reads it. Values
            are validated by the backend before any section is saved.
          </p>
        </div>
      </header>

      {sectionsQuery.isError ? (
        <div className="mt-6 rounded-lg border border-rust/30 bg-rust/5 p-5">
          <p className="text-sm text-rust-deep">
            {errorText(sectionsQuery.error, "Could not load the server settings.")}
          </p>
          <Button
            variant="quiet"
            className="mt-3 h-8 text-xs"
            onClick={() => sectionsQuery.refetch()}
          >
            Try again
          </Button>
        </div>
      ) : sectionsQuery.isPending ? (
        <div className="mt-8 flex items-center gap-2 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Loading configuration…
        </div>
      ) : tabs.length === 0 ? (
        <div className="mt-8 rounded-lg border border-dashed border-line px-6 py-12 text-center">
          <h2 className="font-serif text-xl">No editable settings</h2>
          <p className="mt-2 text-sm text-ink-soft">
            The server did not expose any writable configuration sections.
          </p>
        </div>
      ) : active ? (
        <div className="mt-7 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <aside className="min-w-0">
            <div className="flex gap-1 overflow-x-auto rounded-lg border border-line bg-paper-soft/70 p-1.5 lg:block lg:space-y-1">
              {tabs.map((tab) => (
                <button
                  key={tab.key}
                  ref={tab.key === tabKey ? activeTabRef : undefined}
                  type="button"
                  onClick={() => selectTab(tab.key)}
                  aria-current={tab.key === tabKey ? "page" : undefined}
                  className={`shrink-0 rounded-md px-3 py-2 text-left text-sm transition-colors lg:block lg:w-full ${
                    tab.key === tabKey
                      ? "bg-ink text-paper-soft"
                      : "text-ink-soft hover:bg-paper-deep hover:text-ink"
                  }`}
                >
                  <span className="block">{tab.label}</span>
                  <span
                    className={`mt-0.5 block text-[10px] ${
                      tab.key === tabKey ? "text-paper-soft/65" : "text-ink-faint"
                    }`}
                  >
                    {tab.detail}
                  </span>
                </button>
              ))}
            </div>
            <p className="mt-3 px-1 text-[11px] leading-relaxed text-ink-faint">
              {formatCount(sections.length)} sections · {formatCount(totalProperties)} editable
              fields. Secrets stay masked until replaced.
            </p>
          </aside>

          {active?.section ? (
            <ConfigSectionPanel key={active.key} section={active.section} />
          ) : active?.key === "rate-limits" ? (
            <SourceRateLimitsPanel />
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function AdminSettingsPage() {
  return (
    <AdminGate>
      <AdminSettingsContent />
    </AdminGate>
  );
}
