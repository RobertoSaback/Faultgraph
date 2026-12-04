"use client";

import Link from "next/link";
import { useChat, useSandbox } from "@/components/app-state";
import { clock, duration } from "@/lib/format";

const STATUS: Record<string, string> = {
  running: "Running",
  paused: "Paused",
  finished: "Finished",
  cancelled: "Cancelled",
};

/** The virtual clock. Everything else on screen shows what happened up to this point. */
export function RunBar() {
  const { run, catalogue, busy, notice, control, dismiss, phase } = useSandbox();
  const { open, setOpen, entries } = useChat();
  const speeds = catalogue?.allowed_speeds ?? [1, 5, 10, 30];
  const title = run
    ? run.replay_id
      ? (catalogue?.replays?.find((replay) => replay.replay_id === run.replay_id)?.title ??
        "Replay")
      : (catalogue?.presets.find((preset) => preset.preset_id === run.preset_id)?.title ??
        "Custom scenario")
    : null;
  const live = run && (run.status === "running" || run.status === "paused");
  const marks = run
    ? entries.filter(
        (entry) =>
          entry.view.scenario_run_id === run.scenario_run_id &&
          entry.view.visible_until_ms !== null,
      )
    : [];

  return (
    <header className="border-b border-rule bg-panel">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5 md:px-6">
        <div className="min-w-0">
          <p className="text-[12.5px] text-dim">
            {run?.data_mode === "replay" ? "Replay of recorded data" : "Simulated data"}
          </p>
          <p className="truncate font-medium">
            {run ? title : phase === "loading" ? "Connecting…" : "No scenario running"}
          </p>
        </div>

        {run ? (
          <>
            <p className="numeric font-mono text-[22px] leading-none font-medium text-clock">
              {clock(run.virtual_now_ms)}
              <span className="ml-2 font-sans text-[12.5px] font-normal text-dim">
                of {duration(run.horizon_ms)}, {STATUS[run.status].toLowerCase()}
                {run.status === "running" ? ` at ${run.speed}×` : ""}
              </span>
            </p>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="btn"
                disabled={busy || !live}
                onClick={() => control({ action: run.status === "paused" ? "resume" : "pause" })}
              >
                {run.status === "paused" ? "Resume" : "Pause"}
              </button>
              <fieldset disabled={busy || !live} className="flex">
                <legend className="sr-only">Clock speed</legend>
                {speeds.map((speed, index) => (
                  <label
                    key={speed}
                    className={`numeric cursor-pointer border border-rule px-2 py-[5px] text-[13px] has-checked:border-clock has-checked:bg-clock-soft has-checked:font-medium has-disabled:cursor-not-allowed has-disabled:opacity-45 has-focus-visible:outline-2 has-focus-visible:outline-clock ${
                      index === 0 ? "rounded-l" : "-ml-px"
                    } ${index === speeds.length - 1 ? "rounded-r" : ""}`}
                  >
                    <input
                      type="radio"
                      name="speed"
                      className="sr-only"
                      checked={run.speed === speed}
                      onChange={() => control({ action: "set_speed", speed })}
                    />
                    {speed}×
                  </label>
                ))}
              </fieldset>
              <button
                type="button"
                className="btn"
                disabled={busy || !live}
                onClick={() => control({ action: "advance", advance_ms: 30_000 })}
              >
                Skip 30 s
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy || run.status === "cancelled"}
                onClick={() => control({ action: "reset" })}
              >
                Reset
              </button>
            </div>
          </>
        ) : (
          phase === "ready" && (
            <Link href="/scenarios" className="btn btn-primary">
              Run your first incident
            </Link>
          )
        )}

        <button
          type="button"
          className="btn ml-auto"
          aria-expanded={open}
          aria-controls="investigator"
          onClick={() => setOpen(!open)}
        >
          {open ? "Hide investigator" : "Ask the investigator"}
        </button>
      </div>

      {run && (
        <div
          className="relative h-1.5 bg-paper"
          role="progressbar"
          aria-label="Position of the virtual clock"
          aria-valuemin={0}
          aria-valuemax={run.horizon_ms}
          aria-valuenow={run.virtual_now_ms}
          aria-valuetext={`${clock(run.virtual_now_ms)} of ${duration(run.horizon_ms)}`}
        >
          <div className="hatch absolute inset-0" />
          <div
            className="absolute inset-y-0 left-0 bg-clock transition-[width] duration-1000 ease-linear"
            style={{ width: `${(run.virtual_now_ms / run.horizon_ms) * 100}%` }}
          />
          {marks.map((entry) => (
            <span
              key={entry.view.investigation_id}
              title={`Question asked at ${clock(entry.view.visible_until_ms ?? 0)}`}
              className="absolute -top-0.5 h-2.5 w-0.5 bg-ink"
              style={{
                left: `${((entry.view.visible_until_ms ?? 0) / run.horizon_ms) * 100}%`,
              }}
            />
          ))}
        </div>
      )}

      {notice && (
        <p role="alert" className="flex items-center gap-3 bg-warn-soft px-4 py-1.5 md:px-6">
          {notice}
          <button type="button" className="underline underline-offset-2" onClick={dismiss}>
            Dismiss
          </button>
        </p>
      )}
    </header>
  );
}
