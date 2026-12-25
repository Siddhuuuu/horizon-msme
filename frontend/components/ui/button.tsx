import * as React from "react";
import { cn } from "@/lib/utils";

type BtnVariant = "primary" | "teal" | "outline" | "ghost" | "danger";
type BtnSize = "sm" | "md" | "lg";

const vStyles: Record<BtnVariant, string> = {
  primary: "bg-[#1E293B] text-white hover:bg-slate-800 shadow-xs",
  teal: "bg-[#0F766E] text-white hover:bg-teal-800 shadow-xs",
  outline: "border border-[#E7E5E4] bg-white text-slate-800 hover:bg-stone-50",
  ghost: "bg-transparent text-slate-700 hover:bg-stone-100",
  danger: "bg-rose-600 text-white hover:bg-rose-700",
};

const sStyles: Record<BtnSize, string> = {
  sm: "h-8 px-3 text-xs rounded-lg",
  md: "h-9 px-4 text-sm rounded-xl",
  lg: "h-11 px-5 text-sm rounded-xl",
};

export function Button({
  variant = "primary",
  size = "md",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: BtnVariant;
  size?: BtnSize;
}) {
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-1.5 font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed",
        vStyles[variant],
        sStyles[size],
        className
      )}
      {...props}
    />
  );
}
