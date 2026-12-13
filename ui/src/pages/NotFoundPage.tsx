import { Link, useLocation } from "react-router-dom";

export function NotFoundPage() {
  const location = useLocation();

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <p className="font-serif text-7xl tracking-tight text-rust">404</p>
      <h1 className="mt-4 font-serif text-3xl tracking-tight">Not at this desk.</h1>
      <p className="mt-3 max-w-sm text-sm text-ink-soft">
        <span className="font-mono text-xs text-ink-faint">{location.pathname}</span> is not a
        workbench route yet.
      </p>
      <Link
        to="/"
        className="mt-7 inline-flex h-10 items-center rounded-md bg-ink px-5 text-sm font-medium text-paper-soft transition-colors hover:bg-rust-deep"
      >
        Back to overview
      </Link>
    </div>
  );
}
