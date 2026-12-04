import { describe, expect, it } from "vitest";
import type { Run, Series } from "./api";
import { clock, reading } from "./format";
import { health, isWithheld, lookup } from "./health";
import { citationNumbers, stageLine } from "./stages";

function series(resource: string, metric: string, values: (number | null)[]): Series {
  return {
    resource_id: resource,
    metric,
    statistic: "Sum",
    unit: "Count",
    points: values.map((value, index) => [(index + 1) * 10_000, value]),
  };
}

const WORKER = ["Invocations", "Errors"];
const QUEUE = ["ApproximateNumberOfMessagesVisible", "ApproximateAgeOfOldestMessage"];

describe("health", () => {
  it("is derived from the last three samples, not from the whole run", () => {
    const find = lookup([
      series("order-worker", "Invocations", [5, 5, 5, 5, 5, 5]),
      series("order-worker", "Errors", [5, 5, 5, 0, 0, 0]),
    ]);
    expect(health("order-worker", WORKER, find).state).toBe("ok");
  });

  it("calls a worker failing when at least half of its invocations fail", () => {
    const find = lookup([
      series("order-worker", "Invocations", [4, 4, 4]),
      series("order-worker", "Errors", [2, 2, 2]),
    ]);
    const state = health("order-worker", WORKER, find);
    expect(state.state).toBe("failing");
    expect(state.reading).toBe("6 of 12 invocations failed in the last three samples");
  });

  it("reports a few errors as degraded", () => {
    const find = lookup([
      series("order-worker", "Invocations", [10, 10, 10]),
      series("order-worker", "Errors", [0, 1, 0]),
    ]);
    expect(health("order-worker", WORKER, find).state).toBe("degraded");
  });

  it("never assumes healthy without a sample", () => {
    expect(health("order-worker", WORKER, lookup([])).state).toBe("no-data");
    const gaps = lookup([series("order-worker", "Invocations", [null, null])]);
    expect(health("order-worker", WORKER, gaps).state).toBe("no-data");
    expect(health("orders-table", [], lookup([])).state).toBe("unmonitored");
  });

  it("needs both a rising backlog and old messages to call a queue backed up", () => {
    const rising = series("order-queue", QUEUE[0], [1, 5, 9]);
    const young = lookup([rising, series("order-queue", QUEUE[1], [1, 2, 3])]);
    const old = lookup([rising, series("order-queue", QUEUE[1], [10, 20, 31])]);
    expect(health("order-queue", QUEUE, young).state).toBe("ok");
    expect(health("order-queue", QUEUE, old).state).toBe("degraded");
  });

  it("knows which metrics a run withholds", () => {
    const run = { unavailable: { metrics: [["order-worker", "Duration"]] } } as unknown as Run;
    expect(isWithheld(run, "order-worker", "Duration")).toBe(true);
    expect(isWithheld(run, "order-worker", "Errors")).toBe(false);
  });
});

describe("format", () => {
  it("writes clock positions and keeps gaps distinct from zero", () => {
    expect(clock(0)).toBe("T+00:00");
    expect(clock(134_999)).toBe("T+02:14");
    expect(reading(null, "Count")).toBe("–");
    expect(reading(0, "Count")).toBe("0");
    expect(reading(10_000, "Milliseconds")).toBe("10 s");
    expect(reading(850.5, "Milliseconds")).toBe("850.5 ms");
  });
});

describe("stages", () => {
  it("numbers citations in reading order and covers uncited evidence", () => {
    const numbers = citationNumbers({
      claims: [{ evidence_ids: ["b", "a"] }, { evidence_ids: ["a", "c"] }],
      evidence: [{ evidence_id: "a" }, { evidence_id: "b" }, { evidence_id: "c" }, { evidence_id: "d" }],
    });
    expect([...numbers.entries()]).toEqual([["b", 1], ["a", 2], ["c", 3], ["d", 4]]);
  });

  it("describes a step as a decision", () => {
    expect(stageLine("gate", { decision: "sufficient" })).toBe("Evidence checked: sufficient");
    expect(stageLine("verify", { kept: 7, removed: 0 })).toBe("Claims verified: 7 kept, 0 removed");
    expect(stageLine("something-new", {})).toBe("something-new");
  });
});
