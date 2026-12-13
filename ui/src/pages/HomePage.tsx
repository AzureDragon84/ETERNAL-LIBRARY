import { useQuery } from "@tanstack/react-query";
import { Server } from "lucide-react";

import { useAuth } from "@/auth/store";
import { LlmSummaryCard } from "@/components/admin/LlmSummaryCard";
import { tierLabel } from "@/lib/user";

function useApiPing() {
  return useQuery({
    queryKey: ["meta", "ping"],
    queryFn: async (): Promise<string> => {
      const response = await fetch("/api/ping");
      if (!response.ok) throw new Error(`Server returned ${response.status}`);
      return (await response.json()) as string;
    },
    refetchInterval: 60_000,
    retry: 1,
  });
}

export function HomePage() {
  const { user } = useAuth();
  const ping = useApiPing();
  const name = user?.name?.split(" ")[0] || "there";

  return (
    <div className="mx-auto max-w-5xl">
      <header>
        <h1 className="max-w-2xl font-serif text-4xl leading-tight tracking-tight md:text-5xl">
          Good to see you, {name}.
        </h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-ink-soft">
          The workbench is now the server&apos;s only web UI, built from source and shipped
          with the app. Inspect crawlers, edit live settings, open the translator dashboard,
          and read from the same shell without a fallback build.
        </p>
      </header>

      <div className="mt-10 grid gap-4 md:grid-cols-[1.15fr_1fr]">
        <section className="rounded-lg border border-line bg-paper-soft/70 p-6">
          <div className="flex items-center justify-between">
            <h2 className="font-serif text-xl">Session</h2>
            <span className="rounded-full border border-sage/30 bg-sage-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-sage">
              signed in
            </span>
          </div>
          <dl className="mt-5 space-y-3 text-sm">
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">Email</dt>
              <dd className="truncate font-medium">{user?.email}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">Role</dt>
              <dd className="font-medium capitalize">{user?.role?.toLowerCase()}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">Tier</dt>
              <dd className="font-medium capitalize">{tierLabel(user?.tier)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">Token</dt>
              <dd className="font-mono text-xs">stored · login token</dd>
            </div>
          </dl>
        </section>

        <section className="rounded-lg border border-line bg-paper-soft/70 p-6">
          <div className="flex items-center gap-2">
            <Server className="size-4 text-ink-faint" aria-hidden="true" />
            <h2 className="font-serif text-xl">Connection</h2>
          </div>
          <dl className="mt-5 space-y-3 text-sm">
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">API</dt>
              <dd className={ping.isError ? "font-medium text-rust-deep" : "font-medium"}>
                {ping.isPending ? "checking…" : ping.isError ? "unreachable" : "online"}
              </dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">Transport</dt>
              <dd className="font-mono text-xs">/api</dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-ink-faint">Auth</dt>
              <dd className="font-medium">bearer token</dd>
            </div>
          </dl>
        </section>
      </div>

      {user?.role === "admin" ? <LlmSummaryCard /> : null}
    </div>
  );
}
