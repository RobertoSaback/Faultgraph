"use client";

import { useEffect, useState } from "react";

type Readiness = {
  status: "ready" | "not_ready";
  profile: string;
  components: Record<string, "ok" | "failed">;
};

type State =
  | { kind: "loading" }
  | { kind: "unreachable" }
  | { kind: "loaded"; readiness: Readiness };

export function ApiStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/health/ready", { signal: controller.signal })
      .then(async (response) => {
        // 503 still carries a readiness body; anything else is a proxy or network failure.
        if (response.status !== 200 && response.status !== 503) {
          throw new Error(`unexpected status ${response.status}`);
        }
        setState({ kind: "loaded", readiness: await response.json() });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          console.error(error);
          setState({ kind: "unreachable" });
        }
      });
    return () => controller.abort();
  }, []);

  return (
    <section
      aria-live="polite"
      className="max-w-md rounded-lg border border-border bg-surface p-5"
    >
      <h2 className="text-sm font-semibold">API status</h2>
      {state.kind === "loading" && (
        <p className="mt-2 text-sm text-muted">Checking the API…</p>
      )}
      {state.kind === "unreachable" && (
        <p className="mt-2 text-sm">
          Unreachable. Start the API with <code className="font-mono">make dev</code>.
        </p>
      )}
      {state.kind === "loaded" && (
        <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
          <dt className="text-muted">Status</dt>
          <dd>{state.readiness.status === "ready" ? "Ready" : "Not ready"}</dd>
          <dt className="text-muted">Profile</dt>
          <dd className="font-mono">{state.readiness.profile}</dd>
          {Object.entries(state.readiness.components).map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted capitalize">{name}</dt>
              <dd>{value === "ok" ? "OK" : "Failed"}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
