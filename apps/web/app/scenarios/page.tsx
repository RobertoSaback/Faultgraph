"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ClearData } from "@/components/clear-data";
import { useSandbox } from "@/components/app-state";

type Control = {
  key: string;
  label: string;
  unit: string;
  help: string;
};

/** The controls of the builder, in the order an order travels. Limits come from the API. */
const CONTROLS: Control[] = [
  {
    key: "incoming_requests_per_min",
    label: "Incoming orders",
    unit: "per minute",
    help: "How many orders the API accepts.",
  },
  {
    key: "worker_concurrency",
    label: "Workers",
    unit: "in parallel",
    help: "How many orders are processed at the same time.",
  },
  {
    key: "execution_duration_s",
    label: "Processing time",
    unit: "seconds",
    help: "How long the worker takes with one order.",
  },
  {
    key: "worker_timeout_s",
    label: "Worker timeout",
    unit: "seconds",
    help: "An invocation that takes longer is stopped and counted as failed.",
  },
  {
    key: "visibility_timeout_s",
    label: "Visibility timeout",
    unit: "seconds",
    help: "How long a message stays hidden after a worker takes it. Not shorter than the worker timeout.",
  },
  {
    key: "max_receive_count",
    label: "Attempts before the dead-letter queue",
    unit: "receives",
    help: "A message that fails this many times is moved aside.",
  },
  {
    key: "payload_failure_percent",
    label: "Invalid orders",
    unit: "percent",
    help: "Share of orders with a payload the worker rejects.",
  },
  {
    key: "downstream_failure_percent",
    label: "Storage failures",
    unit: "percent",
    help: "Share of writes that the stores refuse.",
  },
  {
    key: "virtual_duration_s",
    label: "Length of the run",
    unit: "seconds",
    help: "How much virtual time is simulated.",
  },
];

type Bounds = { minimum: number; maximum: number; default: number };

export default function ScenarioLabPage() {
  const router = useRouter();
  const { catalogue, session, run, start, busy, notice } = useSandbox();
  const [preset, setPreset] = useState("lambda-timeout");
  const [replay, setReplay] = useState<string | null>(null);
  const [values, setValues] = useState<Record<string, number>>({});
  const [canWrite, setCanWrite] = useState(true);

  if (!catalogue) return <p className="text-dim">Loading the catalogue…</p>;

  const schema = (catalogue.config_schema as { properties: Record<string, Bounds> }).properties;
  const value = (key: string) => values[key] ?? schema[key].default;
  const conflict = value("visibility_timeout_s") < value("worker_timeout_s");
  const replays = catalogue.replays ?? [];

  async function runPreset(event: FormEvent) {
    event.preventDefault();
    if (await start({ preset_id: preset })) router.push("/");
  }

  async function runReplay(event: FormEvent) {
    event.preventDefault();
    const chosen = replay ?? replays[0]?.replay_id;
    if (chosen && (await start({ replay_id: chosen }))) router.push("/");
  }

  async function runCustom(event: FormEvent) {
    event.preventDefault();
    const config: Record<string, unknown> = { allow_dynamodb_write: canWrite };
    for (const control of CONTROLS) config[control.key] = value(control.key);
    if (await start({ config })) router.push("/");
  }

  return (
    <div className="mx-auto max-w-[1000px] space-y-10">
      <header className="max-w-2xl">
        <h1 className="text-xl font-semibold">Scenario Lab</h1>
        <p className="mt-1 text-dim">
          A scenario run is one execution of the order backend, simulated or replayed from a
          recording, private to this browser session. Starting one replaces the run on screen; earlier answers stay.
          {session ? ` You can start ${session.limits.scenario_runs_per_day} runs a day.` : ""}
        </p>
        {run && (
          <p className="mt-2">
            <ClearData
              scope="scenario_runs"
              label="Clear my scenario runs"
              consequence="This deletes every scenario run of this session with its telemetry. Runs already started still count towards today's limit."
            />
          </p>
        )}
        {notice && (
          <p role="alert" className="mt-2 text-fail">
            {notice}
          </p>
        )}
      </header>

      <form onSubmit={runPreset} aria-labelledby="presets">
        <h2 id="presets" className="font-semibold">
          Ready-made scenarios
        </h2>
        <p className="mb-3 text-[13px] text-dim">
          Each describes what a visitor would notice, not what causes it. Finding the cause is
          the investigator&apos;s job.
        </p>
        <div className="border-t border-rule">
          {catalogue.presets.map((item) => (
            <label
              key={item.preset_id}
              className="flex cursor-pointer gap-3 border-b border-rule px-2 py-2.5 has-checked:bg-clock-soft"
            >
              <input
                type="radio"
                name="preset"
                className="mt-1 accent-[var(--clock)]"
                checked={preset === item.preset_id}
                onChange={() => setPreset(item.preset_id)}
              />
              <span>
                <span className="font-medium">{item.title}</span>
                <span className="block text-dim">{item.description}</span>
              </span>
            </label>
          ))}
        </div>
        <button type="submit" className="btn btn-primary mt-3" disabled={busy}>
          {busy ? "Starting…" : "Run scenario"}
        </button>
      </form>

      {replays.length > 0 && (
        <form onSubmit={runReplay} aria-labelledby="replays">
          <h2 id="replays" className="font-semibold">
            Recorded incidents
          </h2>
          <p className="mb-3 text-[13px] text-dim">
            Telemetry captured once and frozen. A replay shows what was recorded and nothing else;
            identifiers of the account it came from were removed.
          </p>
          <div className="border-t border-rule">
            {replays.map((item) => (
              <label
                key={item.replay_id}
                className="flex cursor-pointer gap-3 border-b border-rule px-2 py-2.5 has-checked:bg-clock-soft"
              >
                <input
                  type="radio"
                  name="replay"
                  className="mt-1 accent-[var(--clock)]"
                  checked={(replay ?? replays[0].replay_id) === item.replay_id}
                  onChange={() => setReplay(item.replay_id)}
                />
                <span>
                  <span className="font-medium">{item.title}</span>
                  <span className="block text-dim">{item.description}</span>
                  <span className="numeric block text-[12.5px] text-dim">
                    {item.origin === "aws"
                      ? `Recorded in AWS${item.region ? ` (${item.region})` : ""}`
                      : "Recorded from a simulation"}{" "}
                    on {item.captured_from.slice(0, 10)}, {Math.round(item.duration_s / 60)} minutes,
                    one sample every {item.metric_period_s} s.
                  </span>
                </span>
              </label>
            ))}
          </div>
          <button type="submit" className="btn btn-primary mt-3" disabled={busy}>
            {busy ? "Starting…" : "Replay incident"}
          </button>
        </form>
      )}

      <form onSubmit={runCustom} aria-labelledby="builder">
        <h2 id="builder" className="font-semibold">
          Build your own incident
        </h2>
        <p className="mb-3 max-w-2xl text-[13px] text-dim">
          Set the load and the limits, and the simulation works out what follows. For example,
          700 orders a minute against 5 workers that need 2 seconds each leaves most orders
          waiting.
        </p>
        <div className="grid gap-x-10 gap-y-4 md:grid-cols-2">
          {CONTROLS.map((control) => {
            const bounds = schema[control.key];
            const invalid = control.key === "visibility_timeout_s" && conflict;
            return (
              <div key={control.key}>
                <div className="flex items-baseline justify-between gap-3">
                  <label htmlFor={control.key} className="font-medium">
                    {control.label}
                  </label>
                  <span className="flex items-baseline gap-1.5 text-[13px] text-dim">
                    <input
                      id={control.key}
                      type="number"
                      min={bounds.minimum}
                      max={bounds.maximum}
                      value={value(control.key)}
                      aria-describedby={`${control.key}-help`}
                      aria-invalid={invalid}
                      onChange={(event) =>
                        setValues({ ...values, [control.key]: Number(event.target.value) })
                      }
                      className="field numeric w-20 text-right font-mono text-ink"
                    />
                    {control.unit}
                  </span>
                </div>
                <input
                  type="range"
                  min={bounds.minimum}
                  max={bounds.maximum}
                  value={value(control.key)}
                  aria-label={`${control.label}, slider`}
                  onChange={(event) =>
                    setValues({ ...values, [control.key]: Number(event.target.value) })
                  }
                  className="mt-1 w-full accent-[var(--clock)]"
                />
                <p
                  id={`${control.key}-help`}
                  className={`text-[12.5px] ${invalid ? "text-fail" : "text-dim"}`}
                >
                  {invalid
                    ? "Raise this to at least the worker timeout, or the queue would hand a message to a second worker while the first still holds it."
                    : `${control.help} ${bounds.minimum} to ${bounds.maximum}.`}
                </p>
              </div>
            );
          })}
          <label className="flex items-start gap-2 md:col-span-2">
            <input
              type="checkbox"
              className="mt-1 accent-[var(--clock)]"
              checked={canWrite}
              onChange={(event) => setCanWrite(event.target.checked)}
            />
            <span>
              <span className="font-medium">The worker may write to orders-table</span>
              <span className="block text-[12.5px] text-dim">
                Untick to simulate a missing permission.
              </span>
            </span>
          </label>
        </div>
        <button type="submit" className="btn btn-primary mt-4" disabled={busy || conflict}>
          {busy ? "Starting…" : "Run simulation"}
        </button>
      </form>

      {run?.config && (
        <section aria-labelledby="current">
          <h2 id="current" className="font-semibold">
            Configuration of the run on screen
          </h2>
          <p className="mb-2 text-[13px] text-dim">
            Shown to you. The investigator is never given it.
          </p>
          <dl className="numeric grid max-w-xl grid-cols-[1fr_auto] gap-x-6 gap-y-0.5">
            {CONTROLS.map((control) => (
              <div key={control.key} className="contents">
                <dt className="text-dim">{control.label}</dt>
                <dd className="text-right font-mono">
                  {String((run.config as Record<string, unknown>)[control.key])} {control.unit}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
    </div>
  );
}
