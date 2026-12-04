"use client";

import { useEffect, useRef } from "react";
import { useChat } from "@/components/app-state";
import { Sparkline } from "@/components/sparkline";
import { citationNumbers } from "@/lib/stages";

const ORIGIN: Record<string, string> = {
  simulated: "Simulated telemetry",
  replay: "Replayed telemetry",
  real: "Observed in a real account",
  document: "Document from the corpus",
};

/** One piece of Evidence, as it was shown to the investigator. */
export function EvidenceDrawer() {
  const { shown, hide, entries } = useChat();
  const dialog = useRef<HTMLDialogElement>(null);
  const entry = entries.find((item) => item.view.investigation_id === shown?.investigationId);
  const answer = entry?.view.answer;
  const evidence =
    answer?.evidence.find((item) => item.evidence_id === shown?.evidenceId) ?? null;
  const number = evidence ? citationNumbers(answer).get(evidence.evidence_id) : undefined;

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (evidence && !element.open) element.showModal();
    if (!evidence && element.open) element.close();
  }, [evidence]);

  const points = (evidence?.data as { points?: [number, number | null][] } | null)?.points;

  return (
    <dialog
      ref={dialog}
      onClose={hide}
      aria-labelledby="evidence-title"
      className="fixed inset-y-0 right-0 left-auto m-0 h-full max-h-none w-full max-w-[520px] border-l border-rule bg-panel p-0 text-ink backdrop:bg-black/40"
    >
      {evidence && (
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-between border-b border-rule px-5 py-3">
            <h2 id="evidence-title" className="font-semibold">
              Evidence {number}
              <span className="ml-2 font-normal text-dim">{evidence.kind}</span>
            </h2>
            <button type="button" className="btn" onClick={hide}>
              Close
            </button>
          </div>
          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              <dt className="text-dim">Origin</dt>
              <dd>{ORIGIN[evidence.origin] ?? evidence.origin}</dd>
              <dt className="text-dim">Source</dt>
              <dd className="break-words">{evidence.source}</dd>
              <dt className="text-dim">Where</dt>
              <dd className="break-words">{evidence.source_ref}</dd>
              {evidence.resource_id && (
                <>
                  <dt className="text-dim">Resource</dt>
                  <dd className="font-mono text-[13px]">{evidence.resource_id}</dd>
                </>
              )}
              <dt className="text-dim">Identifier</dt>
              <dd className="font-mono text-[13px]">{evidence.evidence_id}</dd>
            </dl>

            {points && points.length > 1 && <Sparkline points={points} />}

            <pre
              className={`rounded border border-rule bg-raised p-3 text-[13px] whitespace-pre-wrap ${
                evidence.kind === "document" ? "font-sans" : "font-mono"
              }`}
            >
              {evidence.text}
            </pre>

            {evidence.quality_flags.length > 0 && (
              <p className="text-warn">Flags: {evidence.quality_flags.join(", ")}</p>
            )}
            <p className="text-[12.5px] text-dim">
              This is the text the investigator was given.
              {evidence.kind === "document"
                ? " It was chosen by a search ranking, which orders documents by relevance and says nothing about whether a claim is true."
                : ""}
            </p>
          </div>
        </div>
      )}
    </dialog>
  );
}
