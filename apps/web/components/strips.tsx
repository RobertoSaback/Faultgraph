"use client";

import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useChat, useSandbox } from "@/components/app-state";
import type { Series } from "@/lib/api";
import { clock, reading } from "@/lib/format";
import { isWithheld, lookup } from "@/lib/health";

const WIDTH = 1000;
const HEIGHT = 52;

type Line = { resource: string; metric: string; statistic?: string; name: string; alarm?: boolean };
type Strip = { title: string; note: string; lines: Line[] };

const STRIPS: Strip[] = [
  {
    title: "Orders arriving",
    note: "per period",
    lines: [{ resource: "order-api", metric: "Invocations", name: "accepted" }],
  },
  {
    title: "Worker invocations",
    note: "per period",
    lines: [
      { resource: "order-worker", metric: "Invocations", name: "finished" },
      { resource: "order-worker", metric: "Errors", name: "failed", alarm: true },
    ],
  },
  {
    title: "Worker duration",
    note: "95th percentile",
    lines: [{ resource: "order-worker", metric: "Duration", statistic: "p95", name: "p95" }],
  },
  {
    title: "Messages waiting",
    note: "in order-queue",
    lines: [
      { resource: "order-queue", metric: "ApproximateNumberOfMessagesVisible", name: "waiting" },
    ],
  },
  {
    title: "Oldest message",
    note: "age in order-queue",
    lines: [{ resource: "order-queue", metric: "ApproximateAgeOfOldestMessage", name: "age" }],
  },
  {
    title: "Dead-letter queue",
    note: "messages held",
    lines: [{ resource: "order-dlq", metric: "ApproximateNumberOfMessagesVisible", name: "held" }],
  },
];

function trace(series: Series, horizon: number, top: number): string {
  let path = "";
  let pen = false;
  for (const [offset, value] of series.points) {
    if (value === null) {
      // No sample: lift the pen. A gap is never drawn as zero.
      pen = false;
      continue;
    }
    const x = (offset / horizon) * WIDTH;
    const y = HEIGHT - 3 - (value / top) * (HEIGHT - 8);
    path += `${pen ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
    pen = true;
  }
  return path;
}

function valueAt(series: Series | undefined, offset: number): number | null | undefined {
  return series?.points.find(([at]) => at === offset)?.[1];
}

/**
 * Every metric on one shared time axis that spans the whole run. The part of the axis
 * the clock has not reached is hatched: it is unknown, not empty.
 */
export function Strips() {
  const { run, series } = useSandbox();
  const { entries } = useChat();
  const [cursor, setCursor] = useState<number | null>(null);
  const plot = useRef<HTMLDivElement>(null);

  if (!run) return null;
  const find = lookup(series);
  // A simulation samples every 10 s; a replay of real telemetry every minute.
  const PERIOD = run.metric_period_s * 1000;
  const horizon = run.horizon_ms;
  const now = run.virtual_now_ms;
  const latest = Math.floor(now / PERIOD) * PERIOD;
  const at = cursor ?? latest;
  const marks = entries.filter(
    (entry) =>
      entry.view.scenario_run_id === run.scenario_run_id && entry.view.visible_until_ms != null,
  );
  const minutes = Array.from({ length: Math.floor(horizon / 60_000) + 1 }, (_, i) => i * 60_000);

  function move(event: PointerEvent) {
    const box = plot.current?.getBoundingClientRect();
    if (!box) return;
    const ratio = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    const snapped = Math.round((ratio * horizon) / PERIOD) * PERIOD;
    setCursor(Math.min(Math.max(PERIOD, snapped), Math.max(PERIOD, latest)));
  }

  function key(event: KeyboardEvent) {
    const step = event.key === "ArrowLeft" ? -PERIOD : event.key === "ArrowRight" ? PERIOD : 0;
    if (event.key === "Escape") setCursor(null);
    if (!step) return;
    event.preventDefault();
    setCursor(Math.min(Math.max(PERIOD, at + step), Math.max(PERIOD, latest)));
  }

  return (
    <div>
      <div
        className="relative [--label:150px] md:[--label:190px]"
        tabIndex={0}
        role="group"
        aria-label="Metrics on the run's time axis. Use the left and right arrow keys to read values at another moment."
        onKeyDown={key}
      >
        <div className="grid grid-cols-[var(--label)_minmax(0,1fr)] border-b border-rule pb-1 text-[12.5px] text-dim">
          <p className="numeric" aria-live="polite">
            {cursor === null ? "Latest sample" : "Reading at"}{" "}
            <span className="font-mono text-ink">{clock(at)}</span>
          </p>
          <div className="relative h-4">
            {minutes.map((minute, index) => (
              <span
                key={minute}
                className={`numeric absolute -translate-x-1/2 first:translate-x-0 last:-translate-x-full ${
                  index === 0 || index === minutes.length - 1 ? "" : "hidden sm:block"
                }`}
                style={{ left: `${(minute / horizon) * 100}%` }}
              >
                {clock(minute).slice(2)}
              </span>
            ))}
          </div>
        </div>

        {STRIPS.map((strip) => {
          const found = strip.lines.map((line) => ({
            line,
            series: find(line.resource, line.metric, line.statistic),
            withheld: isWithheld(run, line.resource, line.metric),
          }));
          const values = found.flatMap((item) =>
            (item.series?.points ?? []).map(([, v]) => v).filter((v): v is number => v !== null),
          );
          const top = Math.max(1, ...values);
          const unit = found[0].series?.unit ?? "Count";
          const withheld = found.every((item) => item.withheld);
          return (
            <div
              key={strip.title}
              className="grid grid-cols-[var(--label)_minmax(0,1fr)] border-b border-rule"
            >
              <div className="py-1.5 pr-3">
                <p className="leading-tight font-medium">{strip.title}</p>
                <p className="text-[12px] leading-tight text-dim">{strip.note === "per period" ? `per ${run.metric_period_s} s` : strip.note}</p>
                <p className="numeric mt-0.5 text-[13px]">
                  {withheld
                    ? "Unavailable"
                    : found.map((item) => (
                        <span
                          key={item.line.name}
                          className={`mr-2 ${item.line.alarm ? "text-fail" : ""}`}
                        >
                          <span className="font-medium">
                            {reading(valueAt(item.series, at), item.series?.unit ?? unit)}
                          </span>{" "}
                          {item.line.name}
                        </span>
                      ))}
                </p>
              </div>
              <div className={`relative ${withheld ? "hatch" : ""}`}>
                {withheld ? (
                  <p className="absolute inset-0 flex items-center px-3 text-[13px] text-dim">
                    This metric is not available in this scenario run.
                  </p>
                ) : (
                  <svg
                    viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
                    preserveAspectRatio="none"
                    className="block h-[60px] w-full"
                    aria-hidden
                  >
                    {found.map(
                      (item) =>
                        item.series && (
                          <path
                            key={item.line.name}
                            d={trace(item.series, horizon, top)}
                            fill="none"
                            stroke={item.line.alarm ? "var(--fail)" : "var(--ink)"}
                            strokeWidth={item.line.alarm ? 1.8 : 1.3}
                            strokeLinejoin="round"
                            vectorEffect="non-scaling-stroke"
                          />
                        ),
                    )}
                  </svg>
                )}
                <span className="numeric absolute top-0.5 right-1 text-[11.5px] text-dim">
                  {withheld ? "" : `max ${reading(top, unit)}`}
                </span>
              </div>
            </div>
          );
        })}

        {/* One overlay for the whole stack: the unknown future, question marks and the cursor. */}
        <div
          ref={plot}
          className="absolute inset-y-0 right-0 left-[var(--label)] cursor-crosshair"
          onPointerMove={move}
          onPointerLeave={() => setCursor(null)}
        >
          <div
            className="hatch absolute inset-y-0 right-0 border-l border-clock"
            style={{ left: `${(now / horizon) * 100}%` }}
          />
          {marks.map((entry, index) => (
            <div
              key={entry.view.investigation_id}
              className="absolute inset-y-0 border-l border-dashed border-ink"
              style={{ left: `${((entry.view.visible_until_ms ?? 0) / horizon) * 100}%` }}
            >
              <span className="numeric absolute top-5 left-1 bg-ink px-1 text-[11px] leading-4 text-paper">
                Q{index + 1}
              </span>
            </div>
          ))}
          {cursor !== null && (
            <div
              className="absolute inset-y-0 w-px bg-clock"
              style={{ left: `${(cursor / horizon) * 100}%` }}
            />
          )}
        </div>
      </div>

      <p className="mt-2 text-[12.5px] text-dim">
        The hatched area is the part of the run the clock has not reached. Dashed lines marked
        Q show where a question froze what the investigator could see.
      </p>

      <details className="mt-2">
        <summary className="cursor-pointer text-clock underline underline-offset-2">
          Show the last 12 samples as a table
        </summary>
        <div className="mt-2 overflow-x-auto">
          <table className="numeric w-full min-w-[640px] text-left text-[13px]">
            <thead>
              <tr className="border-b border-rule text-dim">
                <th className="py-1 pr-3 font-medium">Time</th>
                {STRIPS.flatMap((strip) =>
                  strip.lines.map((line) => (
                    <th key={strip.title + line.name} className="py-1 pr-3 font-medium">
                      {strip.title}, {line.name}
                    </th>
                  )),
                )}
              </tr>
            </thead>
            <tbody>
              {Array.from({ length: 12 }, (_, i) => latest - (11 - i) * PERIOD)
                .filter((offset) => offset >= PERIOD)
                .map((offset) => (
                  <tr key={offset} className="border-b border-rule">
                    <th className="py-1 pr-3 font-mono font-normal">{clock(offset)}</th>
                    {STRIPS.flatMap((strip) =>
                      strip.lines.map((line) => {
                        const s = find(line.resource, line.metric, line.statistic);
                        return (
                          <td key={strip.title + line.name} className="py-1 pr-3">
                            {isWithheld(run, line.resource, line.metric)
                              ? "unavailable"
                              : reading(valueAt(s, offset), s?.unit ?? "Count")}
                          </td>
                        );
                      }),
                    )}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
