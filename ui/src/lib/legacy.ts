/**
 * Invite links must target the backend in dev; the production build is served
 * by that same backend, so use the page's own origin there.
 */
const LEGACY_ORIGIN = (
  (import.meta.env.VITE_LEGACY_ORIGIN as string | undefined) ??
  (import.meta.env.DEV ? "http://localhost:8181" : window.location.origin)
).replace(/\/$/, "");

export function legacyAppUrl(path: string): string {
  return `${LEGACY_ORIGIN}${path.startsWith("/") ? path : `/${path}`}`;
}
