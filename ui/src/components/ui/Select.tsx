import { useId, type SelectHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

type SelectProps = SelectHTMLAttributes<HTMLSelectElement> & {
  label: string;
};

export function Select({ label, className, id, children, ...props }: SelectProps) {
  const generatedId = useId();
  const selectId = id ?? generatedId;

  return (
    <div className="space-y-1.5">
      <label htmlFor={selectId} className="block text-xs font-medium tracking-wide text-ink-soft">
        {label}
      </label>
      <select
        id={selectId}
        className={cn(
          "h-10 w-full rounded-md border border-line bg-paper-soft px-3 text-sm text-ink",
          "focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20",
          className,
        )}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}
