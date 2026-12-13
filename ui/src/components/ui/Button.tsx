import type { ButtonHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

type Variant = "primary" | "quiet" | "ghost" | "danger";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
};

const variants: Record<Variant, string> = {
  primary:
    "bg-ink text-paper-soft hover:bg-rust-deep disabled:bg-ink/40 disabled:hover:bg-ink/40",
  quiet:
    "border border-line bg-paper-soft text-ink hover:border-ink/40 hover:bg-paper-deep disabled:opacity-50",
  ghost: "text-ink-soft hover:bg-paper-deep hover:text-ink disabled:opacity-50",
  danger:
    "bg-rust text-paper-soft hover:bg-rust-deep disabled:bg-rust/40 disabled:hover:bg-rust/40",
};

export function Button({ className, variant = "primary", type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex h-10 items-center justify-center gap-2 rounded-md px-4 text-sm font-medium transition-colors",
        variants[variant],
        className,
      )}
      {...props}
    />
  );
}
