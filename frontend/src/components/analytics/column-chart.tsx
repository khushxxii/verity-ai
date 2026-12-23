"use client";

import { useState } from "react";

import { cn } from "@/lib/utils";

export interface Series {
  key: string;
  label: string;
  /** Tailwind background class of the mark. */
  color: string;
}

export interface Column {
  key: string;
  label: string;
  values: Record<string, number>;
}

interface ColumnChartProps {
  title: string;
  series: Series[];
  columns: Column[];
  format: (value: number) => string;
}

const PLOT_HEIGHT = 176;

/** A round number at or above `value`, so that the axis labels are easy to read. */
export function niceCeiling(value: number): number {
  if (value <= 4) return 4;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 4, 6, 8, 10].find((candidate) => candidate * magnitude >= value) ?? 10;
  return step * magnitude;
}

/** Stacked columns over time, with a tooltip for reading values and a table for everyone else. */
export function ColumnChart({ title, series, columns, format }: ColumnChartProps) {
  const [active, setActive] = useState<number | null>(null);
  const total = (column: Column) =>
    series.reduce((sum, { key }) => sum + (column.values[key] ?? 0), 0);
  const top = niceCeiling(Math.max(...columns.map(total)));
  const labelEvery = Math.ceil(columns.length / 6);
  const current = active === null ? undefined : columns[active];

  return (
    <figure aria-label={title}>
      {series.length > 1 && (
        <ul className="mb-3 flex gap-5 text-sm text-muted">
          {series.map(({ key, label, color }) => (
            <li key={key} className="flex items-center gap-2">
              <span className={cn("size-2.5 rounded-[3px]", color)} aria-hidden />
              {label}
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-3" aria-hidden>
        <div
          className="relative w-12 shrink-0 text-right text-xs text-muted"
          style={{ height: PLOT_HEIGHT }}
        >
          {[1, 0.5, 0].map((share) => (
            <span
              key={share}
              className="absolute right-0 -translate-y-1/2"
              style={{ top: (1 - share) * PLOT_HEIGHT }}
            >
              {format(top * share)}
            </span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1">
          <div
            className="relative"
            style={{ height: PLOT_HEIGHT }}
            onPointerLeave={() => setActive(null)}
          >
            <div className="absolute inset-x-0 top-0 border-t" />
            <div className="absolute inset-x-0 top-1/2 border-t" />
            <div className="absolute inset-x-0 bottom-0 border-t border-line-strong" />
            <div className="absolute inset-0 flex">
              {columns.map((column, index) => (
                <div
                  key={column.key}
                  onPointerEnter={() => setActive(index)}
                  className={cn(
                    "flex h-full flex-1 flex-col-reverse items-center gap-0.5",
                    index === active && "bg-ink/4",
                  )}
                >
                  {series.map(({ key, color }, position) => {
                    const value = column.values[key] ?? 0;
                    const isTop = series.slice(position + 1).every((s) => !column.values[s.key]);
                    return value > 0 ? (
                      <div
                        key={key}
                        className={cn("w-3/5 max-w-6", color, isTop && "rounded-t-[4px]")}
                        style={{ height: `${(value / top) * 100}%`, minHeight: 2 }}
                      />
                    ) : null;
                  })}
                </div>
              ))}
            </div>
            {current && active !== null && (
              <div
                className="pointer-events-none absolute top-0 z-10 min-w-36 rounded-lg border bg-surface px-3 py-2 text-sm shadow-overlay"
                style={
                  active < columns.length / 2
                    ? { left: `${((active + 1) / columns.length) * 100}%` }
                    : { right: `${(1 - active / columns.length) * 100}%` }
                }
              >
                <p className="font-medium">{current.label}</p>
                {series.map(({ key, label, color }) => (
                  <p key={key} className="mt-0.5 flex items-center gap-2 whitespace-nowrap">
                    <span className={cn("size-2 rounded-[2px]", color)} />
                    <span className="text-muted">{label}</span>
                    <span className="ml-auto pl-3">{format(current.values[key] ?? 0)}</span>
                  </p>
                ))}
              </div>
            )}
          </div>
          <div className="mt-2 flex text-xs text-muted">
            {columns.map((column, index) => (
              <span key={column.key} className="w-0 flex-1 text-center">
                {index % labelEvery === 0 && (
                  <span className="inline-block whitespace-nowrap">{column.label}</span>
                )}
              </span>
            ))}
          </div>
        </div>
      </div>
      <details className="mt-3 text-sm">
        <summary className="w-fit cursor-pointer text-muted hover:text-ink">Show as table</summary>
        <div className="mt-2 max-h-60 overflow-auto">
          <table className="w-full text-left">
            <thead className="text-muted">
              <tr>
                <th className="py-1 font-medium">Day</th>
                {series.map(({ key, label }) => (
                  <th key={key} className="py-1 text-right font-medium">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {columns.map((column) => (
                <tr key={column.key} className="border-t">
                  <td className="py-1">{column.label}</td>
                  {series.map(({ key }) => (
                    <td key={key} className="py-1 text-right tabular-nums">
                      {format(column.values[key] ?? 0)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
