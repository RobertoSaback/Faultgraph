import type { ReactNode } from "react";

const SECTIONS = [
  "Overview",
  "Scenario Lab",
  "Incidents",
  "Knowledge Base",
  "Retrieval Lab",
  "Evaluations",
  "Agent Traces",
];

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="grid h-full grid-cols-1 md:grid-cols-[220px_1fr] xl:grid-cols-[220px_1fr_380px]">
      <nav
        aria-label="Sections"
        className="hidden border-r border-border bg-surface p-4 md:block"
      >
        <p className="mb-6 font-mono text-sm font-semibold tracking-widest">
          FAULTGRAPH
        </p>
        <ul className="space-y-1 text-sm">
          {SECTIONS.map((section, index) => (
            <li
              key={section}
              aria-current={index === 0 ? "page" : undefined}
              className={
                index === 0
                  ? "rounded-md bg-background px-3 py-2 font-medium"
                  : "px-3 py-2 text-muted"
              }
            >
              {section}
              {index > 0 && <span className="sr-only"> (not built yet)</span>}
            </li>
          ))}
        </ul>
      </nav>
      <main className="min-w-0 overflow-y-auto p-6">{children}</main>
      <aside
        aria-label="Investigator"
        className="hidden border-l border-border bg-surface p-4 xl:block"
      >
        <h2 className="text-sm font-semibold">Investigator</h2>
        <p className="mt-2 text-sm text-muted">
          The investigator arrives in milestone M4.
        </p>
      </aside>
    </div>
  );
}
