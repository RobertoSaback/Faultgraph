"use client";

import { useSandbox } from "@/components/app-state";
import { Glyph } from "@/components/status";
import { health, lookup } from "@/lib/health";

/** Column and row of each resource on the diagram. Order follows the path of an order. */
const PLACE: Record<string, [number, number]> = {
  "order-api": [0, 0],
  "order-queue": [1, 0],
  "order-worker": [2, 0],
  "orders-table": [3, 0],
  "order-dlq": [1, 1],
  "reports-bucket": [3, 1],
};

const TONE = {
  ok: "text-ok",
  degraded: "text-warn",
  failing: "text-fail",
  "no-data": "text-dim",
  unmonitored: "text-dim",
} as const;

const centre = ([column, row]: [number, number]) => [column * 25 + 12.5, row * 50 + 25];

export function TopologyMap() {
  const { topology, series, run, selected, select } = useSandbox();
  if (!topology) return <div className="sheet h-48 animate-pulse" />;
  const find = lookup(series);

  return (
    <div className="overflow-x-auto">
      <div className="relative grid min-w-[760px] grid-cols-4 grid-rows-2 gap-x-8 gap-y-4">
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full text-dim"
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          aria-hidden
        >
          {topology.edges.map(([from, to]) => {
            if (!PLACE[from] || !PLACE[to]) return null;
            const [x1, y1] = centre(PLACE[from]);
            const [x2, y2] = centre(PLACE[to]);
            return (
              <path
                key={`${from}-${to}`}
                d={
                  x1 === x2 || y1 === y2
                    ? `M${x1} ${y1}L${x2} ${y2}`
                    : `M${x1} ${y1}L${(x1 + x2) / 2} ${y1}L${(x1 + x2) / 2} ${y2}L${x2} ${y2}`
                }
                fill="none"
                stroke="currentColor"
                strokeWidth="1.2"
                vectorEffect="non-scaling-stroke"
              />
            );
          })}
        </svg>
        {topology.resources.map((resource) => {
          const place = PLACE[resource.resource_id] ?? [0, 1];
          const state = run
            ? health(resource.resource_id, resource.metrics ?? [], find)
            : { state: "no-data" as const, label: "No scenario running", reading: "" };
          const chosen = selected === resource.resource_id;
          return (
            <button
              key={resource.resource_id}
              type="button"
              aria-pressed={chosen}
              onClick={() => select(chosen ? null : resource.resource_id)}
              style={{ gridColumn: place[0] + 1, gridRow: place[1] + 1 }}
              className={`relative rounded border bg-raised px-3 py-2 text-left ${
                chosen ? "border-clock ring-1 ring-clock" : "border-rule hover:border-dim"
              } ${state.state === "unmonitored" || state.state === "no-data" ? "hatch" : ""}`}
            >
              <span className="flex items-baseline justify-between gap-2">
                <span className="font-mono text-[13px] font-medium">{resource.resource_id}</span>
                <span className="text-[12px] text-dim">{resource.service}</span>
              </span>
              <span className={`mt-1 flex items-center gap-1.5 font-medium ${TONE[state.state]}`}>
                <Glyph tone={state.state} />
                {state.label}
              </span>
              <span className="numeric block min-h-[1.5em] text-[12.5px] text-dim">
                {state.reading}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
