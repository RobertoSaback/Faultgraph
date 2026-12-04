/** How one step of an Investigation is told to a visitor: a decision, never reasoning. */
export function stageLine(stage: string, detail: Record<string, unknown>): string {
  const list = (value: unknown) => (Array.isArray(value) ? value.length : 0);
  switch (stage) {
    case "authorize":
      return detail.scenario_run ? "Scope fixed to this scenario run" : "Scope fixed to documents only";
    case "rewrite":
      return `Question read as: ${String(detail.intent ?? "unknown")}`;
    case "plan":
      return `Plan made: ${list(detail.tools)} telemetry queries`;
    case "collect":
      return Number(detail.attempt) > 0
        ? `More evidence collected (${list(detail.doc_queries)} document searches)`
        : `Telemetry and documents collected (${list(detail.tools)} queries)`;
    case "assemble":
      return `${String(detail.observations ?? 0)} observations and ${String(detail.documents ?? 0)} documents assembled`;
    case "gate":
      return `Evidence checked: ${String(detail.decision ?? "")}`.replace("_", " ");
    case "repair":
      return "Looking for missing evidence";
    case "generate":
      return detail.source === "llm" ? "Answer drafted by the model" : "Answer drafted from computed facts";
    case "verify":
      return `Claims verified: ${String(detail.kept ?? 0)} kept, ${String(detail.removed ?? 0)} removed`;
    case "clarification":
      return "A clarification is needed";
    case "abstain":
      return "Declined: the evidence does not support an answer";
    case "finalize":
      return "Answer recorded";
    default:
      return stage;
  }
}

/** Citation numbers in the order a reader meets them, shared by the answer and the drawer. */
export function citationNumbers(
  answer: { claims: { evidence_ids: string[] }[]; evidence: { evidence_id: string }[] } | null | undefined,
): Map<string, number> {
  const numbers = new Map<string, number>();
  for (const claim of answer?.claims ?? []) {
    for (const id of claim.evidence_ids) {
      if (!numbers.has(id)) numbers.set(id, numbers.size + 1);
    }
  }
  for (const item of answer?.evidence ?? []) {
    if (!numbers.has(item.evidence_id)) numbers.set(item.evidence_id, numbers.size + 1);
  }
  return numbers;
}

export const TERMINAL = new Set([
  "answered",
  "partial",
  "insufficient_evidence",
  "needs_clarification",
  "failed",
  "cancelled",
]);

export const STATUS_TEXT: Record<string, string> = {
  queued: "Queued",
  running: "Investigating",
  answered: "Answered",
  partial: "Partial answer",
  insufficient_evidence: "Not enough evidence",
  needs_clarification: "Needs clarification",
  failed: "Failed",
  cancelled: "Cancelled",
};
