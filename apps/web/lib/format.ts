/** A position on the virtual clock, as `T+mm:ss`. */
export function clock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = String(Math.floor(total / 60)).padStart(2, "0");
  const seconds = String(total % 60).padStart(2, "0");
  return `T+${minutes}:${seconds}`;
}

export function duration(ms: number): string {
  const total = Math.round(ms / 1000);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

/** A measured value with its unit. No sample is shown as a dash, never as zero. */
export function reading(value: number | null | undefined, unit: string): string {
  if (value === null || value === undefined) return "–";
  if (unit === "Milliseconds") {
    return value >= 1000 ? `${trim(value / 1000)} s` : `${trim(value)} ms`;
  }
  if (unit === "Seconds") return `${trim(value)} s`;
  return trim(value);
}

function trim(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

export function elapsed(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`;
}

export function words(identifier: string): string {
  return identifier.replace(/[._]/g, " ");
}
