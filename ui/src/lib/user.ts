const TIERS = ["basic", "premium", "vip"] as const;

export function tierLabel(tier: number | null | undefined): string {
  return TIERS[tier ?? 0] ?? "basic";
}

export function userInitials(
  name: string | null | undefined,
  email: string | null | undefined,
): string {
  const source = (name || email || "?").trim();
  const parts = source.split(/[\s@._-]+/).filter(Boolean);
  return (parts[0]?.[0] ?? "?").concat(parts[1]?.[0] ?? "").toUpperCase();
}
