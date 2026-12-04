"use client";

import { useState } from "react";
import { useSandbox } from "@/components/app-state";
import { severityTone, State } from "@/components/status";
import { api, type RunEvent } from "@/lib/api";
import { clock, words } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const LEVELS = [
  { id: "all", label: "Everything", severity: [] as ("warning" | "error")[] },
  { id: "notable", label: "Warnings and errors", severity: ["warning", "error"] as ("warning" | "error")[] },
  { id: "errors", label: "Errors", severity: ["error"] as ("warning" | "error")[] },
];

function detail(event: RunEvent): string {
  const payload = event.payload as Record<string, unknown>;
  const parts = [];
  if (payload.order_id) parts.push(String(payload.order_id));
  if (payload.error_code) parts.push(String(payload.error_code));
  if (payload.message) parts.push(String(payload.message));
  if (payload.receive_count) parts.push(`receive ${String(payload.receive_count)}`);
  if (payload.version) parts.push(`version ${String(payload.version)}`);
  return parts.join(", ");
}

export function EventFeed() {
  const { run, selected, select } = useSandbox();
  const [level, setLevel] = useState("notable");
  const severity = LEVELS.find((item) => item.id === level)?.severity ?? [];
  const runId = run?.scenario_run_id ?? null;
  // Refreshed with the clock: the key changes whenever the clock or a filter does.
  const key = run ? `${runId}|${run.virtual_now_ms}|${level}|${selected}` : null;
  const { data, last, problem } = useLoad(key, () =>
    api.latestEvents(runId as string, { severity, resourceId: selected }),
  );
  const events = [...((data ?? last)?.events ?? [])].reverse();
  const hidden = run ? (run.unavailable as { logs?: string[] }).logs ?? [] : [];

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <fieldset className="flex flex-wrap gap-x-4">
          <legend className="sr-only">Severity</legend>
          {LEVELS.map((item) => (
            <label key={item.id} className="flex cursor-pointer items-center gap-1.5">
              <input
                type="radio"
                name="level"
                className="accent-[var(--clock)]"
                checked={level === item.id}
                onChange={() => setLevel(item.id)}
              />
              {item.label}
            </label>
          ))}
        </fieldset>
        {selected && (
          <button type="button" className="btn" onClick={() => select(null)}>
            Only {selected}: show all resources
          </button>
        )}
      </div>

      {hidden.length > 0 && (
        <p className="hatch mt-2 rounded border border-rule px-3 py-1.5 text-dim">
          Logs of {hidden.join(", ")} are not available in this scenario run.
        </p>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-fail">
          {problem}
        </p>
      )}

      {!run ? (
        <p className="mt-3 text-dim">Events appear here once a scenario is running.</p>
      ) : events.length === 0 ? (
        <p className="mt-3 text-dim">
          {data ? "Nothing matches these filters up to this point of the clock." : "Loading…"}
        </p>
      ) : (
        <ol className="mt-2 max-h-[420px] overflow-y-auto border-t border-rule">
          {events.map((event) => (
            <li
              key={event.seq}
              className="grid grid-cols-[4.2rem_5.2rem_1fr] items-baseline gap-x-2 border-b border-rule py-1 text-[13px] sm:grid-cols-[4.2rem_5.2rem_8.5rem_1fr]"
            >
              <span className="numeric font-mono text-dim">{clock(event.virtual_offset_ms)}</span>
              <State tone={severityTone(event.severity)}>{event.severity}</State>
              <span className="hidden truncate font-mono sm:block">{event.resource_id}</span>
              <span className="col-span-3 min-w-0 sm:col-span-1">
                {words(event.event_type)}
                <span className="ml-2 text-dim">{detail(event)}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
