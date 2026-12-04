"use client";

import { useState, type FormEvent } from "react";
import { api, describe, type SearchResponse } from "@/lib/api";

const MODES = [
  { id: "hybrid", label: "Hybrid" },
  { id: "bm25", label: "BM25 only" },
  { id: "dense", label: "Dense only" },
] as const;

const EXAMPLES = [
  "Would increasing the worker timeout fix this?",
  "messages keep coming back to the queue",
  "what evidence shows an invalid payload",
];

type Row = { id: string; rank: number; score: string };

export default function RetrievalLabPage() {
  const [query, setQuery] = useState(EXAMPLES[0]);
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("hybrid");
  const [rerank, setRerank] = useState(true);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [focus, setFocus] = useState<string | null>(null);

  async function search(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setPending(true);
    setProblem(null);
    try {
      const next = await api.search({ query: query.trim(), mode, rerank, final_top_k: 8 });
      setResponse(next);
      setFocus(next.result.selected[0] ?? null);
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setPending(false);
    }
  }

  const result = response?.result;
  const excerpts = new Map((response?.excerpts ?? []).map((item) => [item.chunk_id, item]));
  const section = (id: string) => excerpts.get(id)?.section_path.join(" › ") || id;
  const document = (id: string) => excerpts.get(id)?.title.replace(/^Runbook: /, "") ?? "";

  const columns: { title: string; note: string; rows: Row[] }[] = [];
  if (result) {
    for (const [method, hits] of Object.entries(result.lists)) {
      columns.push({
        title: method === "bm25" ? "BM25" : "Dense",
        note: method === "bm25" ? "matching words" : "matching meaning",
        rows: hits
          .slice(0, 10)
          .map((hit) => ({ id: hit.chunk_id, rank: hit.rank, score: hit.raw_score.toFixed(3) })),
      });
    }
    const fused = [...result.candidates]
      .filter((candidate) => candidate.rrf_score != null)
      .sort((a, b) => (a.rank_before_rerank ?? a.rank) - (b.rank_before_rerank ?? b.rank));
    if (fused.length) {
      columns.push({
        title: "Fused",
        note: "reciprocal rank fusion",
        rows: fused.slice(0, 10).map((candidate) => ({
          id: candidate.chunk_id,
          rank: candidate.rank_before_rerank ?? candidate.rank,
          score: (candidate.rrf_score ?? 0).toFixed(4),
        })),
      });
    }
    columns.push({
      title: "Final",
      note: result.config.rerank && !result.warnings.includes("reranker_unavailable")
        ? "after the reranker"
        : "no reranking",
      rows: result.selected.map((id, index) => {
        const candidate = result.candidates.find((item) => item.chunk_id === id);
        return {
          id,
          rank: index + 1,
          score: candidate?.rerank_score != null ? candidate.rerank_score.toFixed(2) : "",
        };
      }),
    });
  }
  const shown = focus ? excerpts.get(focus) : undefined;

  return (
    <div className="mx-auto max-w-[1180px] space-y-6">
      <header className="max-w-2xl">
        <h1 className="text-xl font-semibold">Retrieval Lab</h1>
        <p className="mt-1 text-dim">
          Search the runbooks and see every stage of the ranking. Each search runs now, against
          the index that the investigator uses.
        </p>
      </header>

      <form onSubmit={search} className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <label htmlFor="query" className="sr-only">
            Search query
          </label>
          <input
            id="query"
            value={query}
            maxLength={500}
            onChange={(event) => setQuery(event.target.value)}
            className="field min-w-0 flex-1 basis-80"
          />
          <button type="submit" className="btn btn-primary" disabled={pending}>
            {pending ? "Searching…" : "Search"}
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <fieldset className="flex gap-4">
            <legend className="sr-only">Retrieval mode</legend>
            {MODES.map((item) => (
              <label key={item.id} className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="radio"
                  name="mode"
                  className="accent-[var(--clock)]"
                  checked={mode === item.id}
                  onChange={() => setMode(item.id)}
                />
                {item.label}
              </label>
            ))}
          </fieldset>
          <label className="flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              className="accent-[var(--clock)]"
              checked={rerank}
              onChange={(event) => setRerank(event.target.checked)}
            />
            Rerank the candidates
          </label>
        </div>
        <p className="text-[13px] text-dim">
          Try:{" "}
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className="mr-3 text-clock underline underline-offset-2"
              onClick={() => setQuery(example)}
            >
              {example}
            </button>
          ))}
        </p>
      </form>

      {problem && (
        <p role="alert" className="text-fail">
          {problem}
        </p>
      )}

      {result && (
        <>
          {result.degraded && (
            <p className="hatch rounded border border-rule px-3 py-2">
              This search ran in a reduced mode: {result.warnings.join(", ").replaceAll("_", " ")}.
              The columns show what actually ran.
            </p>
          )}
          <p className="numeric text-[13px] text-dim">
            Index {result.index_version}. Time spent:{" "}
            {Object.entries(result.timings_ms)
              .map(([stage, ms]) => `${stage} ${ms.toFixed(1)} ms`)
              .join(", ")}
            . Scores are raw outputs of each method and cannot be compared across columns.
          </p>

          <div className="overflow-x-auto">
            <div
              className="grid min-w-[760px] gap-4"
              style={{ gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))` }}
            >
              {columns.map((column) => (
                <section key={column.title}>
                  <h2 className="flex items-baseline gap-2 border-b border-ink pb-1 font-semibold">
                    {column.title}
                    <span className="text-[12.5px] font-normal text-dim">{column.note}</span>
                  </h2>
                  <ol>
                    {column.rows.map((row) => (
                      <li key={row.id}>
                        <button
                          type="button"
                          aria-pressed={focus === row.id}
                          onClick={() => setFocus(row.id)}
                          className={`grid w-full grid-cols-[1.4rem_1fr_auto] gap-1.5 border-b border-rule px-1 py-1 text-left text-[13px] ${
                            focus === row.id ? "bg-clock-soft" : "hover:bg-panel"
                          }`}
                        >
                          <span className="numeric text-dim">{row.rank}</span>
                          <span className="min-w-0">
                            <span className="block truncate">{section(row.id)}</span>
                            <span className="block truncate text-[12px] text-dim">
                              {document(row.id)}
                            </span>
                          </span>
                          <span className="numeric font-mono text-[12px] text-dim">
                            {row.score}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ol>
                </section>
              ))}
            </div>
          </div>

          {shown && (
            <section className="sheet max-w-3xl p-4" aria-live="polite">
              <h2 className="font-semibold">
                {[shown.title, ...shown.section_path].join(" › ")}
              </h2>
              <p className="font-mono text-[12px] text-dim">{shown.section_id}</p>
              <p className="mt-2 whitespace-pre-wrap">{shown.text}</p>
            </section>
          )}
        </>
      )}
    </div>
  );
}
