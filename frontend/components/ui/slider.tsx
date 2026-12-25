"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export function Slider({
  value,
  min,
  max,
  step = 1,
  onChange,
  accentClass = "accent-[#0F766E]",
  className,
  ariaLabel,
}: {
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (value: number) => void;
  accentClass?: string;
  className?: string;
  ariaLabel?: string;
}) {
  return (
    <input
      type="range"
      aria-label={ariaLabel}
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(parseFloat(e.target.value))}
      className={cn(
        "w-full h-2 rounded-lg bg-stone-200 cursor-pointer",
        accentClass,
        className
      )}
    />
  );
}
