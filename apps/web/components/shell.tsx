"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useChat, useSandbox } from "@/components/app-state";
import { ChatPanel } from "@/components/chat";
import { ClearData } from "@/components/clear-data";
import { EvidenceDrawer } from "@/components/evidence-drawer";
import { RunBar } from "@/components/run-bar";

const SECTIONS = [
  { href: "/", label: "Overview" },
  { href: "/scenarios", label: "Scenario Lab" },
  { href: "/retrieval", label: "Retrieval Lab" },
  { href: "/traces", label: "Agent Traces" },
  { href: "/evaluations", label: "Evaluations" },
  { href: "/knowledge", label: "Knowledge Base" },
];

function toggleTheme() {
  const root = document.documentElement;
  const dark =
    root.dataset.theme === "dark" ||
    (!root.dataset.theme && window.matchMedia("(prefers-color-scheme: dark)").matches);
  root.dataset.theme = dark ? "light" : "dark";
}

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { phase, session } = useSandbox();
  const { open } = useChat();

  return (
    <div
      className={`grid h-full grid-cols-1 grid-rows-[auto_minmax(0,1fr)] md:grid-cols-[200px_minmax(0,1fr)] md:grid-rows-1 ${
        open ? "xl:grid-cols-[200px_minmax(0,1fr)_420px]" : ""
      }`}
    >
      <nav
        aria-label="Sections"
        className="flex items-center gap-4 border-b border-rule bg-panel px-4 py-2 md:flex-col md:items-stretch md:gap-0 md:border-r md:border-b-0 md:px-3 md:py-4"
      >
        <Link href="/" className="px-2 text-[17px] font-semibold tracking-tight md:mb-5">
          FaultGraph
        </Link>
        <ul className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
          {SECTIONS.map((section) => {
            const current = pathname === section.href;
            return (
              <li key={section.href}>
                <Link
                  href={section.href}
                  aria-current={current ? "page" : undefined}
                  className={`block rounded px-2 py-1.5 whitespace-nowrap ${
                    current
                      ? "bg-clock-soft font-medium text-ink"
                      : "text-dim hover:bg-paper hover:text-ink"
                  }`}
                >
                  {section.label}
                </Link>
              </li>
            );
          })}
        </ul>
        <div className="mt-auto hidden space-y-3 px-2 text-[12.5px] text-dim md:block">
          <p>
            Everything here is simulated or replayed from a recording. Nothing reads or changes a
            real cloud account.
          </p>
          <p>
            A question you ask may be sent to a language model service, which writes the answer
            from the evidence found. Do not type personal data.
          </p>
          {session && (
            <p className="numeric">
              {session.limits.investigations_left_today} of {session.limits.investigations_per_day}{" "}
              investigations left today
            </p>
          )}
          <p>
            <ClearData
              scope="all"
              label="Clear everything I did here"
              consequence="This deletes your questions, answers, traces and scenario runs."
            />
          </p>
          <button type="button" className="underline underline-offset-2" onClick={toggleTheme}>
            Switch light and dark
          </button>
        </div>
      </nav>

      <div className="flex min-h-0 min-w-0 flex-col">
        <RunBar />
        <main className="min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-6">
          {phase === "down" ? (
            <div role="alert" className="sheet max-w-xl p-5">
              <h1 className="text-base font-semibold">The API is not answering</h1>
              <p className="mt-1 text-dim">
                Start it with <code className="font-mono">make dev</code>, then reload this page.
              </p>
            </div>
          ) : (
            children
          )}
        </main>
      </div>

      <ChatPanel />
      <EvidenceDrawer />
    </div>
  );
}
