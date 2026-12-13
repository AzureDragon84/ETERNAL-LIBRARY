/** A `/static` URL for a stored file, gated by the signed-in token. */
export function staticFileUrl(path: string | null | undefined, token: string | null): string | null {
  if (!path || !token) return null;
  const clean = path
    .replace(/^\/+/, "")
    .split("/")
    .map((part) => encodeURIComponent(part))
    .join("/");
  return `/static/${clean}?token=${encodeURIComponent(token)}`;
}
