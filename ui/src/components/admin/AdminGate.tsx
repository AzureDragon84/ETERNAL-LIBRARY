import { ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "@/auth/store";

export function AdminGate({ children }: { children: ReactNode }) {
  const { user } = useAuth();

  if (user?.role !== "admin") {
    return (
      <div className="mx-auto max-w-xl rounded-lg border border-rust/30 bg-rust/5 p-6">
        <ShieldAlert className="size-7 text-rust" aria-hidden="true" />
        <h1 className="mt-4 font-serif text-3xl tracking-tight">Admins only</h1>
        <p className="mt-3 text-sm leading-relaxed text-ink-soft">
          This console can change server configuration and open the translator dashboard.
          Sign in with an administrator account to use it.
        </p>
        <Link
          to="/"
          className="mt-5 inline-flex text-sm text-rust-deep underline-offset-4 hover:underline"
        >
          Back to the workbench
        </Link>
      </div>
    );
  }

  return <>{children}</>;
}
