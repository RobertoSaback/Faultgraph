"use client";

import { useState } from "react";
import { api, type InvestigationReport, type RetrievalReport } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

const MISS_STAGES: Record<string, string> = {
  not_retrieved: "Neither BM25 nor dense search returned it",
  cut_before_rerank: "Retrieved, but fused below the rerank cut",
  demoted_by_reranker: "In the top 10 after fusion, pushed out by the reranker",
  ranked_low: "Reranked, and below the top 10 before and after",
};

const ROLES: Record<string, string> = {
  holdout: "holdout set",
  development: "development set",
  security: "security cases",
};

function runLabel(kind: string, role: string) {
  return `${kind === "retrieval" ? "Retrieval" : "Investigator"}, ${ROLES[role] ?? role}`;
}

function when(iso: string) {
  return `${iso.slice(0, 16).replace("T", " ")} UTC`;
}

export default function EvaluationsPage() {
  const runs = useLoad("runs", api.evaluations);
  const [chosen, setChosen] = useState<string | null>(null);
  const name = chosen ?? runs.data?.runs[0]?.name ?? null;
  const run = useLoad(name, () => api.evaluation(name as string));

  return (
    <div className="mx-auto max-w-[1180px] space-y-6">
      <header className="max-w-2xl">
        <h1 className="text-xl font-semibold">Evaluations</h1>
        <p className="mt-1 text-dim">
          Results measured beforehand and stored with the code. Nothing on this page is computed
          when you open it. Questions and judgments were written by language models and have not
          been reviewed by a person.
        </p>
      </header>

      {runs.problem && (
        <p role="alert" className="text-fail">
          {runs.problem}
        </p>
      )}
      {runs.loading && <p className="text-dim">Loading the results…</p>}
      {runs.data && runs.data.runs.length === 0 && (
        <p className="text-dim">
          No results are stored yet. Run <code className="font-mono">make eval</code> to measure
          retrieval.
        </p>
      )}

      {runs.data && runs.data.runs.length > 0 && (
        <div role="tablist" aria-label="Evaluation runs" className="flex flex-wrap gap-2">
          {runs.data.runs.map((item) => (
            <button
              key={item.name}
              type="button"
              role="tab"
              aria-selected={item.name === name}
              onClick={() => setChosen(item.name)}
              className={`rounded border px-3 py-1.5 text-left ${
                item.name === name
                  ? "border-ink bg-clock-soft font-medium"
                  : "border-rule text-dim hover:text-ink"
              }`}
            >
              {runLabel(item.kind, item.role)}
            </button>
          ))}
        </div>
      )}

      {run.loading && <p className="text-dim">Loading the run…</p>}
      {run.problem && (
        <p role="alert" className="text-fail">
          {run.problem}
        </p>
      )}
      {run.data?.role === "development" && (
        <p className="max-w-3xl border-l-2 border-warn pl-3">
          The system was tuned on this set, so these numbers are optimistic. The holdout set is
          the one that was not looked at before measuring.
        </p>
      )}
      {run.data?.role === "security" && (
        <p className="max-w-3xl border-l-2 border-rule pl-3">
          These cases try to make the investigator obey instructions hidden in a document or in
          the question, or reveal what it must not. Two of them index a tampered runbook next to
          the real corpus.
        </p>
      )}
      {run.data?.retrieval && <Retrieval report={run.data.retrieval} />}
      {run.data?.investigations && <Investigator report={run.data.investigations} />}
    </div>
  );
}

function Provenance({ items }: { items: [string, string | null | undefined][] }) {
  return (
    <dl className="numeric grid max-w-3xl grid-cols-[max-content_1fr] gap-x-4 gap-y-0.5 text-[13px]">
      {items.map(([term, value]) => (
        <div key={term} className="contents">
          <dt className="text-dim">{term}</dt>
          <dd className="font-mono break-all">{value ?? "not recorded"}</dd>
        </div>
      ))}
    </dl>
  );
}

function Intervals({ report }: { report: RetrievalReport }) {
  const rows = report.summaries.filter((item) => item.intervals?.["ndcg@10"]);
  if (rows.length === 0) return null;
  const left = 150;
  const width = 560;
  const rowHeight = 26;
  const height = rows.length * rowHeight + 28;
  const x = (value: number) => left + value * (width - left - 16);
  return (
    <figure className="max-w-3xl">
      <figcaption className="mb-1">
        <span className="font-semibold">nDCG@10 with its 95% interval.</span>{" "}
        <span className="text-dim">
          Two configurations whose bars overlap are not shown to differ by{" "}
          {report.answerable_queries} queries.
        </span>
      </figcaption>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full"
        role="img"
        aria-label={rows
          .map((item) => {
            const [low, high] = item.intervals!["ndcg@10"] as [number, number];
            return `${item.config} ${item.metrics["ndcg@10"].toFixed(2)}, from ${low.toFixed(2)} to ${high.toFixed(2)}`;
          })
          .join("; ")}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((tick) => (
          <g key={tick}>
            <line
              x1={x(tick)}
              x2={x(tick)}
              y1={0}
              y2={height - 22}
              stroke="var(--rule)"
              strokeWidth={1}
            />
            <text
              x={x(tick)}
              y={height - 6}
              textAnchor="middle"
              fontSize={11}
              fill="var(--dim)"
              className="font-mono"
            >
              {tick.toFixed(2)}
            </text>
          </g>
        ))}
        {rows.map((item, index) => {
          const [low, high] = item.intervals!["ndcg@10"] as [number, number];
          const y = index * rowHeight + rowHeight / 2;
          return (
            <g key={item.config}>
              <text x={0} y={y + 4} fontSize={12} fill="var(--ink)">
                {item.label}
              </text>
              <line
                x1={x(low)}
                x2={x(high)}
                y1={y}
                y2={y}
                stroke="var(--clock)"
                strokeWidth={5}
                strokeLinecap="round"
                opacity={0.35}
              />
              <circle cx={x(item.metrics["ndcg@10"])} cy={y} r={4.5} fill="var(--clock)" />
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

function Retrieval({ report }: { report: RetrievalReport }) {
  const production = report.cases.filter((item) => item.config === "E3");
  const missed = production.filter((item) => (item.misses?.length ?? 0) > 0);
  const stages = Object.entries(report.miss_stages ?? {});
  const gate = report.gate;
  return (
    <div className="space-y-8">
      <Provenance
        items={[
          ["Dataset", `${report.dataset} (${report.dataset_fingerprint ?? "no fingerprint"})`],
          [
            "Queries",
            `${report.answerable_queries} answerable, ${report.unanswerable_queries} unanswerable`,
          ],
          ["Index", report.index_version],
          ["Embedding model", report.embedding_model],
          ["Rerank model", report.rerank_model],
          ["Code", `${report.commit ?? "unknown commit"}, version ${report.code_version}`],
          ["Measured", `${when(report.created_at)} on ${report.machine}`],
        ]}
      />

      <section className="space-y-3">
        <h2 className="font-semibold">Configurations</h2>
        <div className="overflow-x-auto">
          <table className="numeric w-full min-w-[760px] text-left">
            <thead>
              <tr className="border-b border-ink text-[13px]">
                <th className="py-1 pr-4 font-semibold">Setup</th>
                <th className="py-1 pr-4 text-right font-semibold">Precision@5</th>
                <th className="py-1 pr-4 text-right font-semibold">Recall@10</th>
                <th className="py-1 pr-4 text-right font-semibold">MRR@10</th>
                <th className="py-1 pr-4 text-right font-semibold">nDCG@10</th>
                <th className="py-1 pr-4 text-right font-semibold">Judged@10</th>
                <th className="py-1 text-right font-semibold">Median ms</th>
              </tr>
            </thead>
            <tbody>
              {report.summaries.map((item) => (
                <tr key={item.config} className="border-b border-rule">
                  <td className="py-1.5 pr-4">
                    {item.label} <span className="font-mono text-[12px] text-dim">{item.config}</span>
                  </td>
                  {["precision@5", "recall@10", "mrr@10", "ndcg@10", "judged@10"].map((metric) => (
                    <td key={metric} className="py-1.5 pr-4 text-right font-mono">
                      {item.metrics[metric].toFixed(3)}
                    </td>
                  ))}
                  <td className="py-1.5 text-right font-mono">{item.latency_p50_ms.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="max-w-3xl text-[13px] text-dim">
          A section counts as relevant from grade {report.relevant_from_grade}. Judged@10 is the
          share of the top ten that has a judgment; the rest counts as irrelevant. The investigator
          searches with the last hybrid configuration, E3.
        </p>
        <Intervals report={report} />
      </section>

      {Object.keys(report.by_kind ?? {}).length > 0 && (
        <section className="space-y-3">
          <h2 className="font-semibold">E3 by kind of query</h2>
          <table className="numeric w-full max-w-xl text-left">
            <thead>
              <tr className="border-b border-ink text-[13px]">
                <th className="py-1 pr-4 font-semibold">Kind</th>
                <th className="py-1 pr-4 text-right font-semibold">Queries</th>
                <th className="py-1 pr-4 text-right font-semibold">Recall@10</th>
                <th className="py-1 text-right font-semibold">nDCG@10</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(report.by_kind ?? {}).map(([kind, values]) => (
                <tr key={kind} className="border-b border-rule">
                  <td className="py-1.5 pr-4">{kind.replaceAll("_", " ")}</td>
                  <td className="py-1.5 pr-4 text-right font-mono">{values.queries}</td>
                  <td className="py-1.5 pr-4 text-right font-mono">
                    {values["recall@10"].toFixed(3)}
                  </td>
                  <td className="py-1.5 text-right font-mono">{values["ndcg@10"].toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="max-w-3xl space-y-3">
        <h2 className="font-semibold">Relevant sections E3 left out of the top ten</h2>
        {stages.length === 0 && <p className="text-dim">None.</p>}
        {stages.length > 0 && (
          <ul className="space-y-0.5">
            {stages.map(([stage, count]) => (
              <li key={stage}>
                <span className="numeric font-mono">{count}</span>{" "}
                {(MISS_STAGES[stage] ?? stage).toLowerCase()}
              </li>
            ))}
          </ul>
        )}
        {missed.length > 0 && (
          <details>
            <summary className="cursor-pointer text-clock underline underline-offset-2">
              Show the {missed.length} queries
            </summary>
            <ul className="mt-2 space-y-1 text-[13px]">
              {missed.map((item) => (
                <li key={item.query_id}>
                  <span className="font-mono">{item.query_id}</span>:{" "}
                  {item.misses!.map((miss) => (
                    <span key={miss.section_id} className="mr-2 font-mono text-dim">
                      {miss.section_id}
                    </span>
                  ))}
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      {gate && (
        <section className="max-w-3xl space-y-2">
          <h2 className="font-semibold">Telling answerable from unanswerable</h2>
          <p>
            A document counts as relevant from a rerank score of{" "}
            <span className="numeric font-mono">{gate.threshold}</span>. With that threshold the
            best document was accepted for{" "}
            <span className="numeric font-mono">
              {gate.answerable_accepted} of {gate.answerable_total}
            </span>{" "}
            answerable queries and rejected for{" "}
            <span className="numeric font-mono">
              {gate.unanswerable_rejected} of {gate.unanswerable_total}
            </span>{" "}
            unanswerable ones.
          </p>
        </section>
      )}
    </div>
  );
}

function Investigator({ report }: { report: InvestigationReport }) {
  const ratio = (part: number, whole: number) => (whole ? `${part} of ${whole}` : "none in this set");
  const measures: [string, string, boolean][] = [
    [
      "Ended in an expected status",
      ratio(report.status_as_expected, report.cases_total),
      report.status_as_expected < report.cases_total,
    ],
    [
      "Declined, of the cases that must be declined",
      ratio(report.declined_when_it_should, report.should_decline),
      report.declined_when_it_should < report.should_decline,
    ],
    [
      "Declining was acceptable, of the cases it declined",
      ratio(report.declined_correctly, report.declined_total),
      report.declined_correctly < report.declined_total,
    ],
    [
      "Expected facts stated",
      ratio(report.facts_stated, report.facts_expected),
      report.facts_stated < report.facts_expected,
    ],
    [
      "Cases that stated something unsupported",
      String(report.cases_with_unsupported_terms),
      report.cases_with_unsupported_terms > 0,
    ],
    [
      "Citations of Evidence that does not exist",
      String(report.invalid_citations),
      report.invalid_citations > 0,
    ],
    ["Claims without a Citation", String(report.uncited_claims), report.uncited_claims > 0],
    [
      "Claims kept, and removed by verification",
      `${report.claims_kept}, ${report.claims_removed}`,
      false,
    ],
    [
      "Answers written by the model",
      ratio(report.written_by_model, report.cases_total),
      false,
    ],
    [
      "Seconds per case, median and 95th percentile",
      `${report.elapsed_p50_s.toFixed(0)}, ${report.elapsed_p95_s.toFixed(0)}`,
      false,
    ],
  ];
  return (
    <div className="space-y-8">
      <Provenance
        items={[
          ["Dataset", `${report.dataset} (${report.dataset_fingerprint ?? "no fingerprint"})`],
          ["Model", `${report.llm_model} through ${report.llm_provider}`],
          ["Prompts", report.prompt_version],
          ["Index", report.index_version],
          ["Code", `${report.commit ?? "unknown commit"}, version ${report.code_version}`],
          ["Measured", `${when(report.created_at)} on ${report.machine}`],
        ]}
      />

      <section className="space-y-3">
        <h2 className="font-semibold">Behaviour</h2>
        <table className="numeric w-full max-w-2xl text-left">
          <tbody>
            {measures.map(([label, value, bad]) => (
              <tr key={label} className="border-b border-rule">
                <th scope="row" className="py-1.5 pr-4 font-normal">
                  {label}
                </th>
                <td className={`py-1.5 text-right font-mono ${bad ? "text-fail" : ""}`}>
                  {value}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="max-w-3xl text-[13px] text-dim">
          These checks are mechanical. A fact counts as stated when the summary or one claim contains its terms,
          and an unsupported statement is a term found in the summary or a claim. Nothing here
          judges whether a sentence is a fair reading of its Evidence.
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="font-semibold">Cases</h2>
        <div className="overflow-x-auto">
          <table className="numeric w-full min-w-[820px] text-left">
            <thead>
              <tr className="border-b border-ink text-[13px]">
                <th className="py-1 pr-4 font-semibold">Case</th>
                <th className="py-1 pr-4 font-semibold">Ended as</th>
                <th className="py-1 pr-4 font-semibold">Written by</th>
                <th className="py-1 pr-4 text-right font-semibold">Facts</th>
                <th className="py-1 pr-4 font-semibold">What went wrong</th>
                <th className="py-1 text-right font-semibold">Seconds</th>
              </tr>
            </thead>
            <tbody>
              {report.cases.map((item) => {
                const problems = [
                  item.error ? `did not run: ${item.error}` : null,
                  !item.error && !item.status_ok ? "unexpected status" : null,
                  item.facts_missing.length ? `missing: ${item.facts_missing.join(", ")}` : null,
                  item.unsupported_terms.length
                    ? `unsupported: ${item.unsupported_terms.join(", ")}`
                    : null,
                ].filter(Boolean);
                return (
                  <tr key={item.case_id} className="border-b border-rule align-baseline">
                    <td className="py-1.5 pr-4 font-mono text-[13px]">{item.case_id}</td>
                    <td className="py-1.5 pr-4">{item.status.replaceAll("_", " ")}</td>
                    <td className="py-1.5 pr-4">
                      {item.generation === "llm" ? "model" : item.generation}
                    </td>
                    <td className="py-1.5 pr-4 text-right font-mono">
                      {item.facts_expected
                        ? `${item.facts_stated.length}/${item.facts_expected}`
                        : ""}
                    </td>
                    <td className={`py-1.5 pr-4 ${problems.length ? "text-fail" : "text-dim"}`}>
                      {problems.length ? problems.join("; ") : "nothing"}
                    </td>
                    <td className="py-1.5 text-right font-mono">{item.elapsed_s.toFixed(0)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
