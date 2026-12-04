"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export default function KnowledgePage() {
  const sources = useLoad("sources", api.sources);
  const [open, setOpen] = useState<string | null>(null);
  const chunks = useLoad(open, () => api.chunks(open as string));

  return (
    <div className="mx-auto max-w-[1180px] space-y-6">
      <header className="max-w-2xl">
        <h1 className="text-xl font-semibold">Knowledge Base</h1>
        <p className="mt-1 text-dim">
          The documents the investigator may cite. All of them were written for this project.
        </p>
      </header>

      {sources.problem && (
        <p role="alert" className="text-fail">
          {sources.problem}
        </p>
      )}
      {sources.loading && <p className="text-dim">Loading the index…</p>}

      {sources.data && (
        <>
          <p className="numeric text-[13px] text-dim">
            Index {sources.data.index_version}, built{" "}
            {sources.data.created_at.slice(0, 16).replace("T", " ")} UTC with chunker{" "}
            {sources.data.chunker_version}: {sources.data.sources.length} documents in{" "}
            {sources.data.chunk_count} chunks.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left">
              <thead>
                <tr className="border-b border-ink text-[13px]">
                  <th className="py-1 pr-4 font-semibold">Document</th>
                  <th className="py-1 pr-4 font-semibold">Kind</th>
                  <th className="py-1 pr-4 font-semibold">Services</th>
                  <th className="py-1 pr-4 text-right font-semibold">Chunks</th>
                  <th className="py-1 font-semibold">Rights</th>
                </tr>
              </thead>
              <tbody>
                {sources.data.sources.map((source) => (
                  <tr key={source.source_id} className="border-b border-rule align-baseline">
                    <td className="py-1.5 pr-4">
                      <button
                        type="button"
                        aria-expanded={open === source.source_id}
                        className="text-left font-medium text-clock underline underline-offset-2"
                        onClick={() => setOpen(open === source.source_id ? null : source.source_id)}
                      >
                        {source.title}
                      </button>
                      <span className="block font-mono text-[12px] text-dim">
                        {source.source_ref}
                      </span>
                    </td>
                    <td className="py-1.5 pr-4">{source.type.replaceAll("_", " ")}</td>
                    <td className="py-1.5 pr-4">{source.services.join(", ")}</td>
                    <td className="numeric py-1.5 pr-4 text-right font-mono">
                      {source.chunk_count}
                    </td>
                    <td className="py-1.5">{source.rights_review.replaceAll("_", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {open && (
        <section aria-live="polite" className="max-w-3xl space-y-4">
          <h2 className="font-semibold">Chunks of {open}</h2>
          {chunks.loading && <p className="text-dim">Loading…</p>}
          {chunks.problem && <p className="text-fail">{chunks.problem}</p>}
          {chunks.data?.chunks.map((chunk) => (
            <article key={chunk.chunk_id} className="border-l-2 border-rule pl-4">
              <h3 className="font-medium">{chunk.section_path.join(" › ") || chunk.title}</h3>
              <p className="numeric font-mono text-[12px] text-dim">
                {chunk.chunk_id}, about {chunk.token_estimate} tokens
              </p>
              <p className="mt-1 whitespace-pre-wrap">{chunk.text}</p>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}
