import type { ReactNode } from "react";

type Tone = "ok" | "degraded" | "failing" | "no-data" | "unmonitored" | "neutral";

const COLOUR: Record<Tone, string> = {
  ok: "text-ok",
  degraded: "text-warn",
  failing: "text-fail",
  "no-data": "text-dim",
  unmonitored: "text-dim",
  neutral: "text-clock",
};

/** A state is always a shape and a word, so it never depends on colour alone. */
export function Glyph({ tone }: { tone: Tone }) {
  const common = { width: 10, height: 10, viewBox: "0 0 10 10", "aria-hidden": true } as const;
  if (tone === "ok") {
    return (
      <svg {...common}>
        <circle cx="5" cy="5" r="4" fill="currentColor" />
      </svg>
    );
  }
  if (tone === "degraded") {
    return (
      <svg {...common}>
        <path d="M5 0.8 9.6 9.2H0.4Z" fill="currentColor" />
      </svg>
    );
  }
  if (tone === "failing") {
    return (
      <svg {...common}>
        <path d="M1.5 1.5 8.5 8.5M8.5 1.5 1.5 8.5" stroke="currentColor" strokeWidth="2.2" />
      </svg>
    );
  }
  if (tone === "neutral") {
    return (
      <svg {...common}>
        <rect x="1.5" y="1.5" width="7" height="7" fill="currentColor" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <circle
        cx="5"
        cy="5"
        r="3.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeDasharray={tone === "no-data" ? "2 1.6" : undefined}
      />
    </svg>
  );
}

export function State({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 font-medium ${COLOUR[tone]}`}>
      <Glyph tone={tone} />
      {children}
    </span>
  );
}

export function investigationTone(status: string): Tone {
  if (status === "answered") return "ok";
  if (status === "failed") return "failing";
  if (status === "queued" || status === "running") return "neutral";
  if (status === "cancelled") return "unmonitored";
  return "degraded";
}

export function severityTone(severity: string): Tone {
  if (severity === "error") return "failing";
  if (severity === "warning") return "degraded";
  return "unmonitored";
}
