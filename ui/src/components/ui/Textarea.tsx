import { useId, type TextareaHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

type TextareaProps = TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string;
  error?: string;
};

export function Textarea({ label, error, className, id, ...props }: TextareaProps) {
  const generatedId = useId();
  const textareaId = id ?? generatedId;

  return (
    <div className="space-y-1.5">
      <label
        htmlFor={textareaId}
        className="block text-xs font-medium tracking-wide text-ink-soft"
      >
        {label}
      </label>
      <textarea
        id={textareaId}
        className={cn(
          "min-h-24 w-full resize-y rounded-md border border-line bg-paper-soft px-3 py-2.5 text-sm leading-relaxed text-ink placeholder:text-ink-faint",
          "focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20",
          error && "border-rust",
          className,
        )}
        aria-invalid={Boolean(error)}
        {...props}
      />
      {error ? <p className="text-xs text-rust-deep">{error}</p> : null}
    </div>
  );
}
