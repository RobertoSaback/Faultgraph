import type { Run, Series } from "./api";

/**
 * What the dashboard says about a resource. Derived from the metrics that are visible
 * at the run's clock and from nothing else: never from the name of the preset.
 */
export type Health = {
  state: "ok" | "degraded" | "failing" | "no-data" | "unmonitored";
  label: string;
  reading: string;
};

type Lookup = (resource: string, metric: string, statistic?: string) => Series | undefined;

export function lookup(series: Series[]): Lookup {
  return (resource, metric, statistic) =>
    series.find(
      (item) =>
        item.resource_id === resource &&
        item.metric === metric &&
        (statistic === undefined || item.statistic === statistic),
    );
}

/** Values of the last `periods` samples, skipping periods without a sample. */
export function recent(series: Series | undefined, periods = 3): number[] {
  if (!series) return [];
  return series.points
    .slice(-periods)
    .map(([, value]) => value)
    .filter((value): value is number => value !== null);
}

export function last(series: Series | undefined): number | null {
  const values = recent(series, 1);
  return values.length ? values[0] : null;
}

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

export function isWithheld(run: Run, resource: string, metric: string): boolean {
  const withheld = (run.unavailable as { metrics?: [string, string][] }).metrics ?? [];
  return withheld.some(([r, m]) => r === resource && m === metric);
}

export function health(resource: string, metrics: string[], find: Lookup): Health {
  if (metrics.length === 0) {
    return { state: "unmonitored", label: "Not monitored", reading: "No metrics configured" };
  }
  const waiting: Health = { state: "no-data", label: "No data yet", reading: "Waiting for a sample" };

  if (resource === "order-worker") {
    const invocations = recent(find(resource, "Invocations"));
    const errors = recent(find(resource, "Errors"));
    if (!invocations.length) return waiting;
    const finished = sum(invocations);
    const failed = sum(errors);
    const text = `${failed} of ${finished} invocations failed in the last three samples`;
    if (finished > 0 && failed / finished >= 0.5) {
      return { state: "failing", label: "Failing", reading: text };
    }
    if (failed > 0) return { state: "degraded", label: "Errors", reading: text };
    return { state: "ok", label: "Healthy", reading: `${finished} invocations in the last three samples` };
  }

  if (resource === "order-queue") {
    const visible = recent(find(resource, "ApproximateNumberOfMessagesVisible"));
    const age = last(find(resource, "ApproximateAgeOfOldestMessage"));
    if (!visible.length) return waiting;
    const now = visible[visible.length - 1];
    const text = `${now} waiting, oldest ${age ?? "–"} s`;
    const rising = visible.length > 1 && now > visible[0];
    if (rising && (age ?? 0) >= 30) return { state: "degraded", label: "Backing up", reading: text };
    return { state: "ok", label: "Healthy", reading: text };
  }

  if (resource === "order-dlq") {
    const held = last(find(resource, "ApproximateNumberOfMessagesVisible"));
    if (held === null) return waiting;
    if (held > 0) return { state: "degraded", label: "Holding messages", reading: `${held} dead-lettered` };
    return { state: "ok", label: "Empty", reading: "0 dead-lettered" };
  }

  const invocations = recent(find(resource, metrics[0]));
  if (!invocations.length) return waiting;
  return { state: "ok", label: "Healthy", reading: `${sum(invocations)} requests in the last three samples` };
}
