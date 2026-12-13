import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { useAuth } from "@/auth/store";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { FullPageSpinner, Spinner } from "@/components/ui/Spinner";

type LocationState = { from?: string } | null;

export function LoginPage() {
  const { login, status } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const from = (location.state as LocationState)?.from ?? "/";

  if (status === "loading") return <FullPageSpinner label="Checking session" />;
  if (status === "authenticated") return <Navigate to={from} replace />;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      await login(email.trim(), password);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Sign in failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.05fr_1fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-ink px-10 py-12 text-paper-soft lg:flex">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-40"
          style={{
            backgroundImage:
              "radial-gradient(600px 300px at 20% 0%, rgba(176,74,42,0.35), transparent 65%), radial-gradient(500px 320px at 90% 100%, rgba(111,127,99,0.35), transparent 60%)",
          }}
        />
        <div className="relative">
          <p className="font-serif text-2xl tracking-tight">Eternal Library</p>
          <p className="mt-2 text-[10px] uppercase tracking-[0.26em] text-paper-soft/70">
            Workbench
          </p>
        </div>

        <div className="relative max-w-md">
          <p className="text-[11px] uppercase tracking-[0.24em] text-paper-soft/65">
            Editorial workbench
          </p>
          <h1 className="mt-5 font-serif text-5xl leading-[1.05] tracking-tight">
            A quiet desk for loud libraries.
          </h1>
          <p className="mt-6 max-w-sm text-sm leading-relaxed text-paper-soft/75">
            Crawl, translate, summarize and bind — with the queue, the glossary and the
            text all in one place.
          </p>
        </div>

        <p className="relative text-[11px] text-paper-soft/65">
          Self-hosted · GPL-3.0 · your data stays here
        </p>
      </section>

      <section className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-9 lg:hidden">
            <p className="font-serif text-2xl tracking-tight">Eternal Library</p>
            <p className="mt-1 text-[10px] uppercase tracking-[0.22em] text-ink-faint">
              Workbench
            </p>
          </div>

          <p className="text-[10px] font-medium uppercase tracking-[0.22em] text-rust">
            Sign in
          </p>
          <h2 className="mt-3 font-serif text-3xl tracking-tight">Back to the desk.</h2>
          <p className="mt-2 text-sm text-ink-soft">
            Use the email and password for this Eternal Library instance.
          </p>

          <form className="mt-8 space-y-4" onSubmit={handleSubmit}>
            <Input
              label="Email or username"
              type="text"
              name="email"
              autoComplete="username"
              placeholder="admin or you@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              autoFocus
            />
            <Input
              label="Password"
              type="password"
              name="password"
              autoComplete="current-password"
              placeholder="••••••••"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />

            {error ? (
              <p
                role="alert"
                className="rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
              >
                {error}
              </p>
            ) : null}

            <Button type="submit" className="w-full" disabled={pending}>
              {pending ? <Spinner /> : null}
              {pending ? "Signing in…" : "Sign in"}
            </Button>
          </form>

          <p className="mt-6 text-xs leading-relaxed text-ink-faint">
            Desktop builds open this page with a one-time session. If it expired, sign in
            again with your account.
          </p>
        </div>
      </section>
    </div>
  );
}
