import { useId, type InputHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

type InputProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  error?: string;
  help?: string;
};

export function Input({ label, error, help, className, id, ...props }: InputProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;

  return (
    <div className="space-y-1.5">
      <label htmlFor={inputId} className="block text-xs font-medium tracking-wide text-ink-soft">
        {label}
      </label>
      <input
        id={inputId}
        className={cn(
          "h-11 w-full rounded-md border border-line bg-paper-soft px-3 text-sm text-ink placeholder:text-ink-faint",
          "focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20",
          error && "border-rust",
          className,
        )}
        aria-invalid={Boolean(error)}
        {...props}
      />
      {error ? (
        <p className="text-xs text-rust-deep">{error}</p>
      ) : help ? (
        <p className="text-[11px] leading-relaxed text-ink-faint">{help}</p>
      ) : null}
    </div>
  );
}
