"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useChat, useSandbox, type Entry } from "@/components/app-state";
import { investigationTone, State } from "@/components/status";
import type { Claim } from "@/lib/api";
import { clock, elapsed } from "@/lib/format";
import { citationNumbers, STATUS_TEXT } from "@/lib/stages";

const SUGGESTIONS = [
  "Why are customer orders not being processed?",
  "Is the queue backing up, and since when?",
  "What does the runbook say about a worker timeout?",
];

const GROUPS: { kind: Claim["kind"]; title: string; note: string }[] = [
  { kind: "finding", title: "Findings", note: "Each cites the Evidence it rests on" },
  { kind: "hypothesis", title: "Hypotheses", note: "Possible, not confirmed" },
  { kind: "recommendation", title: "Recommendations", note: "For a person to decide" },
];

export function ChatPanel() {
  const { open, setOpen, entries, ask, asking, problem } = useChat();
  const { run, session, catalogue } = useSandbox();
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const count = entries.length;
  const steps = entries.reduce((total, entry) => total + entry.stages.length, 0);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [count, steps]);

  if (!open) return null;

  const left = session?.limits.investigations_left_today ?? null;
  const scope = run && run.status !== "cancelled";
  const title =
    catalogue?.presets.find((preset) => preset.preset_id === run?.preset_id)?.title ??
    "the custom scenario";

  async function submit(event: FormEvent) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || asking) return;
    if (await ask(question)) setDraft("");
  }

  return (
    <aside
      id="investigator"
      aria-label="Investigator"
      className="fixed inset-y-0 right-0 z-20 flex w-full max-w-[420px] flex-col border-l border-rule bg-panel shadow-xl xl:static xl:z-auto xl:max-w-none xl:shadow-none"
    >
      <div className="flex items-center justify-between border-b border-rule px-4 py-2.5">
        <h2 className="font-semibold">Investigator</h2>
        <button type="button" className="btn xl:hidden" onClick={() => setOpen(false)}>
          Close
        </button>
      </div>

      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-4 py-4">
        {entries.length === 0 && (
          <div className="space-y-3">
            <p>
              Ask about what the dashboard shows. The investigator reads the same telemetry
              and the runbooks, and every claim it makes points at its evidence.
            </p>
            <ul className="space-y-1.5">
              {SUGGESTIONS.map((suggestion) => (
                <li key={suggestion}>
                  <button
                    type="button"
                    className="text-left text-clock underline underline-offset-2"
                    onClick={() => setDraft(suggestion)}
                  >
                    {suggestion}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {entries.map((entry) => (
          <EntryView
            key={entry.view.investigation_id}
            entry={entry}
            current={entry.view.scenario_run_id === (run?.scenario_run_id ?? null)}
          />
        ))}
        <div ref={end} />
      </div>

      <form onSubmit={submit} className="border-t border-rule px-4 py-3">
        <label htmlFor="question" className="text-[12.5px] text-dim">
          {scope
            ? `Asks about ${title}, as observed up to the moment you ask`
            : "No scenario running: questions about the documents are answered; questions about an incident need a scenario"}
        </label>
        <textarea
          id="question"
          rows={2}
          maxLength={1000}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) submit(event);
          }}
          placeholder="Ask a question"
          className="field mt-1 w-full resize-none"
        />
        {problem && (
          <p role="alert" className="mt-1 text-fail">
            {problem}
          </p>
        )}
        <div className="mt-2 flex items-center justify-between gap-3">
          <p className="numeric text-[12.5px] text-dim">
            {left === null ? "" : `${left} left today`}
          </p>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={asking || !draft.trim() || left === 0}
          >
            {asking ? "Sending…" : "Ask"}
          </button>
        </div>
      </form>
    </aside>
  );
}

function EntryView({ entry, current }: { entry: Entry; current: boolean }) {
  const { cancel, show } = useChat();
  const { run } = useSandbox();
  const { view, stages } = entry;
  const answer = view.answer;
  const replayed = answer
    ? answer.data_mode === "replay"
    : run?.scenario_run_id === view.scenario_run_id && run?.data_mode === "replay";
  const numbered = citationNumbers(answer);

  return (
    <article className="space-y-2.5">
      <h3 className="font-medium">{view.question}</h3>
      <p className="text-[12.5px] text-dim">
        {view.visible_until_ms === null || view.visible_until_ms === undefined
          ? "Documents only"
          : `${replayed ? "Replayed data" : "Simulated data"}, observed up to ${clock(view.visible_until_ms)}`}
        {!current && view.scenario_run_id ? " of an earlier scenario run" : ""}
      </p>

      <p aria-live="polite">
        <State tone={investigationTone(view.status)}>
          {STATUS_TEXT[view.status] ?? view.status}
        </State>
      </p>

      {!view.is_terminal && (
        <>
          <ol className="space-y-0.5 border-l border-rule pl-3 text-[13px] text-dim">
            {stages.map((stage) => (
              <li key={stage.seq}>{stage.line}</li>
            ))}
            <li className="text-ink">
              {view.status === "queued" ? "Waiting for a worker…" : "Working…"}
            </li>
          </ol>
          <button
            type="button"
            className="btn"
            disabled={view.cancel_requested}
            onClick={() => cancel(view.investigation_id)}
          >
            {view.cancel_requested ? "Cancelling…" : "Cancel"}
          </button>
        </>
      )}

      {answer && (
        <>
          <p>{answer.summary}</p>
          {answer.clarification_question && <p>{answer.clarification_question}</p>}

          {GROUPS.map((group) => {
            const claims = answer.claims.filter((claim) => claim.kind === group.kind);
            if (!claims.length) return null;
            return (
              <section key={group.kind}>
                <h4 className="mt-3 flex items-baseline gap-2 text-[13px] font-semibold">
                  {group.title}
                  <span className="font-normal text-dim">{group.note}</span>
                </h4>
                <ul className="mt-1 space-y-2">
                  {claims.map((claim) => (
                    <li key={claim.claim_id} className="border-l-2 border-rule pl-3">
                      {claim.text}{" "}
                      <span className="inline-flex flex-wrap gap-1 align-baseline">
                        {claim.evidence_ids.map((id) => (
                          <button
                            key={id}
                            type="button"
                            className="numeric rounded-sm border border-clock px-1 text-[12px] leading-4 text-clock hover:bg-clock-soft"
                            aria-label={`Evidence ${numbered.get(id) ?? id}`}
                            onClick={() => show(view.investigation_id, id)}
                          >
                            {numbered.get(id) ?? "?"}
                          </button>
                        ))}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}

          {answer.limitations.length > 0 && (
            <section>
              <h4 className="mt-3 text-[13px] font-semibold">What this answer cannot say</h4>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {answer.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </section>
          )}

          <p className="text-[12.5px] text-dim">
            {answer.generation === "llm"
              ? `Written by ${answer.model_id ?? "a language model"}, then checked against the evidence.`
              : answer.generation === "deterministic"
                ? "No language model was used: this answer was assembled from computed facts."
                : "No answer text was generated."}{" "}
            Took {elapsed(answer.usage.elapsed_ms)}.{" "}
            <Link
              href={`/traces#${view.investigation_id}`}
              className="text-clock underline underline-offset-2"
            >
              Inspect the trace
            </Link>
          </p>
        </>
      )}

      {view.is_terminal && !answer && (
        <p className="text-dim">
          {view.status === "cancelled"
            ? "Stopped before an answer was written. The daily allowance is not refunded."
            : "The investigation stopped without an answer. You can ask again."}
        </p>
      )}
    </article>
  );
}
