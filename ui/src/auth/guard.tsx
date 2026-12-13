import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { useAuth } from "@/auth/store";
import { FullPageSpinner } from "@/components/ui/Spinner";

function AuthErrorScreen({ message, onRetry }: { message: string | null; onRetry: () => void }) {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <p className="text-[10px] font-medium uppercase tracking-[0.22em] text-rust">
        Session check
      </p>
      <h1 className="mt-3 font-serif text-3xl tracking-tight">Could not reach Eternal Library</h1>
      <p className="mt-3 max-w-sm text-sm leading-relaxed text-ink-soft">
        {message ?? "The server may be restarting. Your session is still saved."}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-6 inline-flex h-9 items-center rounded-md bg-ink px-4 text-xs font-medium text-paper-soft transition-opacity hover:opacity-85"
      >
        Try again
      </button>
    </div>
  );
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { status, error, retry } = useAuth();
  const location = useLocation();

  if (status === "loading") return <FullPageSpinner label="Restoring session" />;
  if (status === "error") return <AuthErrorScreen message={error} onRetry={retry} />;
  if (status !== "authenticated") {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }
  return <>{children}</>;
}
