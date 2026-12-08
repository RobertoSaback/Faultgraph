"use client";

import { useState } from "react";
import { useSandbox } from "@/components/app-state";
import type { ClearScope } from "@/lib/api";

/** A delete that asks once before it happens, in place, and says why it could not. */
export function ClearData({
  scope,
  label,
  consequence,
}: {
  scope: ClearScope;
  label: string;
  consequence: string;
}) {
  const { clear } = useSandbox();
  const [step, setStep] = useState<"idle" | "confirm" | "working">("idle");
  const [problem, setProblem] = useState<string | null>(null);

  const run = async () => {
    setStep("working");
    setProblem(await clear(scope));
    setStep("idle");
  };

  if (step === "idle") {
    return (
      <span className="text-[13px]">
        <button
          type="button"
          className="text-dim underline underline-offset-2 hover:text-ink"
          onClick={() => {
            setProblem(null);
            setStep("confirm");
          }}
        >
          {label}
        </button>
        {problem && (
          <span role="alert" className="ml-2 text-fail">
            {problem}
          </span>
        )}
      </span>
    );
  }
  return (
    <span className="text-[13px]" role="group" aria-label={label}>
      <span className="text-dim">{consequence}</span>{" "}
      <button
        type="button"
        className="ml-1 font-medium text-fail underline underline-offset-2"
        disabled={step === "working"}
        onClick={run}
      >
        {step === "working" ? "Deleting…" : "Delete"}
      </button>
      <button
        type="button"
        className="ml-3 underline underline-offset-2"
        disabled={step === "working"}
        onClick={() => setStep("idle")}
      >
        Keep
      </button>
    </span>
  );
}
