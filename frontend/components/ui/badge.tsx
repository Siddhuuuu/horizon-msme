import * as React from "react";
import { cn } from "@/lib/utils";

type Variant = "default" | "good" | "warn" | "risk" | "outline" | "teal";

const styles: Record<Variant, string> = {
  default: "bg-slate-100 text-slate-800 border-slate-200",
  good: "bg-emerald-50 text-emerald-700 border-emerald-200",
  warn: "bg-amber-50 text-amber-800 border-amber-200",
  risk: "bg-rose-50 text-rose-700 border-rose-200",
  outline: "bg-white text-slate-700 border-[#E7E5E4]",
  teal: "bg-teal-50 text-[#0F766E] border-teal-200",
};

export function Badge({
  variant = "default",
  className,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & { variant?: Variant }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium leading-tight",
        styles[variant],
        className
      )}
      {...props}
    />
  );
}
