"use client";

import { useEffect, useState } from "react";
import { useSandbox } from "@/components/app-state";
import { ClearData } from "@/components/clear-data";
import { investigationTone, State } from "@/components/status";
import { api } from "@/lib/api";
import { elapsed } from "@/lib/format";
import { STATUS_TEXT } from "@/lib/stages";
import { useLoad } from "@/lib/use-load";

function render(value: unknown): string {
  if (Array.isArray(value)) {
    return value.map((item) => (typeof item === "object" ? JSON.stringify(item) : String(item))).join("\n");
  }
  if (value !== null && typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export default function TracesPage() {
  const [chosen, setChosen] = useState<string | null>(null);
  const { clearedCount } = useSandbox();
  const list = useLoad(`investigations:${clearedCount}`, api.investigations);

  useEffect(() => {
    const read = () => setChosen(window.location.hash.slice(1) || null);
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  const id = chosen ?? list.data?.[0]?.investigation_id ?? null;
  const trace = useLoad(id, () => api.trace(id as string));
  const picked = list.data?.find((item) => item.investigation_id === id);

  return (
    <div className="mx-auto max-w-[1180px] space-y-6">
      <header className="max-w-2xl">
        <h1 className="text-xl font-semibold">Agent Traces</h1>
        <p className="mt-1 text-dim">
          What each step of an investigation decided, and how long it took. These are records of
          decisions and tool calls. Prompts and model reasoning are not stored.
        </p>
        {list.data && list.data.length > 0 && (
          <p className="mt-2">
            <ClearData
              scope="investigations"
              label="Clear my questions and traces"
              consequence="This deletes every question, answer and trace of this session, and does not give questions back."
            />
          </p>
        )}
      </header>

      {list.problem && (
        <p role="alert" className="text-fail">
          {list.problem}
        </p>
      )}
      {list.data?.length === 0 && (
        <p className="text-dim">
          No investigation yet in this session. Ask the investigator a question and its trace
          appears here.
        </p>
      )}

      <div className="grid gap-8 lg:grid-cols-[300px_minmax(0,1fr)]">
        <nav aria-label="Investigations of this session">
          <ul className="border-t border-rule">
            {list.data?.map((item) => (
              <li key={item.investigation_id}>
                <a
                  href={`#${item.investigation_id}`}
                  aria-current={item.investigation_id === id ? "true" : undefined}
                  className={`block border-b border-rule px-2 py-2 ${
                    item.investigation_id === id ? "bg-clock-soft" : "hover:bg-panel"
                  }`}
                >
                  <span className="line-clamp-2 font-medium">{item.question}</span>
                  <span className="text-[13px]">
                    <State tone={investigationTone(item.status)}>
                      {STATUS_TEXT[item.status] ?? item.status}
                    </State>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </nav>

        {trace.data && (
          <div className="min-w-0 space-y-6">
            {picked && <h2 className="font-semibold">{picked.question}</h2>}
            {trace.data.usage && (
              <dl className="numeric flex flex-wrap gap-x-8 gap-y-1">
                {(
                  [
                    ["Total time", elapsed(trace.data.usage.elapsed_ms)],
                    ["Model calls", trace.data.usage.llm_calls],
                    ["Tool calls", trace.data.usage.tool_calls],
                    ["Document searches", trace.data.usage.searches],
                    ["Corrective attempts", trace.data.usage.corrective_attempts],
                    ["Tokens in / out", `${trace.data.usage.input_tokens} / ${trace.data.usage.output_tokens}`],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-[12.5px] text-dim">{label}</dt>
                    <dd className="font-mono font-medium">{value}</dd>
                  </div>
                ))}
              </dl>
            )}

            {trace.data.trace.length === 0 ? (
              <p className="text-dim">
                This investigation has no recorded steps: it has not finished, or it stopped
                before the first one.
              </p>
            ) : (
              <ol className="border-l border-rule">
                {trace.data.trace.map((step, index) => (
                  <li key={index} className="relative pb-4 pl-5">
                    <span className="absolute top-[7px] -left-[4px] h-[7px] w-[7px] bg-clock" />
                    <h3 className="numeric flex items-baseline gap-3 font-medium">
                      <span className="font-mono">{step.node}</span>
                      <span className="text-[12.5px] font-normal text-dim">
                        {elapsed(step.elapsed_ms)}
                      </span>
                    </h3>
                    <dl className="mt-1 grid grid-cols-1 gap-x-4 gap-y-0.5 text-[12.5px] sm:grid-cols-[9rem_minmax(0,1fr)]">
                      {Object.entries(step.detail ?? {}).map(([key, value]) => (
                        <div key={key} className="contents">
                          <dt className="text-dim">{key.replaceAll("_", " ")}</dt>
                          <dd className="font-mono [overflow-wrap:anywhere] whitespace-pre-wrap">
                            {render(value)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </li>
                ))}
              </ol>
            )}

            {trace.data.gate && (
              <section>
                <h3 className="font-semibold">
                  Quality gate: {trace.data.gate.decision.replaceAll("_", " ")}
                </h3>
                <ul className="mt-1 space-y-0.5">
                  {trace.data.gate.checks.map((check) => (
                    <li key={check.name}>
                      <State tone={check.passed ? "ok" : "failing"}>
                        {check.passed ? "Passed" : "Not met"}
                      </State>{" "}
                      {check.name}
                      {check.detail ? <span className="text-dim"> ({check.detail})</span> : null}
                    </li>
                  ))}
                </ul>
                {trace.data.gate.prohibited_claims.length > 0 && (
                  <p className="mt-2 text-dim">
                    Not allowed to claim: {trace.data.gate.prohibited_claims.join("; ")}.
                  </p>
                )}
              </section>
            )}
          </div>
        )}
        {trace.problem && (
          <p role="alert" className="text-fail">
            {trace.problem}
          </p>
        )}
      </div>
    </div>
  );
}
