import type { components } from "./api-types";

type Schemas = components["schemas"];

export type Session = Schemas["SessionResponse"];
export type Run = Schemas["ScenarioRunView"];
export type Catalogue = Schemas["CatalogueResponse"];
export type Preset = Schemas["PresetSummary"];
export type Topology = Schemas["TopologyResponse"];
export type Resource = Schemas["Resource"];
export type Series = Schemas["Series"];
export type SeriesResponse = Schemas["SeriesResponse"];
export type RunEvent = Schemas["EventView"];
export type RunEvents = Schemas["EventsResponse"];
export type Investigation = Schemas["InvestigationView"];
export type Cleared = Schemas["Cleared"];
export type ClearScope = Schemas["ClearBody"]["scope"];
export type Answer = Schemas["Answer"];
export type Claim = Schemas["Claim"];
export type Evidence = Schemas["Evidence"];
export type Trace = Schemas["TraceView"];
export type SearchResponse = Schemas["SearchResponse"];
export type SearchBody = Schemas["SearchBody"];
export type Sources = Schemas["SourcesResponse"];
export type Chunks = Schemas["ChunksResponse"];
export type Readiness = Schemas["Readiness"];
export type EvaluationRuns = Schemas["RunsResponse"];
export type EvaluationRun = Schemas["RunDetail"];
export type RetrievalReport = Schemas["EvaluationReport"];
export type InvestigationReport = Schemas["AgentReport"];

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryable: boolean,
  ) {
    super(message);
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  return fetch(path.startsWith("/api/") ? path : BASE + path, {
    ...init,
    headers: init?.body
      ? { "content-type": "application/json", ...init.headers }
      : init?.headers,
  });
}

let opening: Promise<Session> | null = null;

/** Open an anonymous session, once, however many requests discover they need one. */
export function openSession(): Promise<Session> {
  opening ??= send("/sessions", { method: "POST" })
    .then((response) => parse<Session>(response))
    .finally(() => {
      opening = null;
    });
  return opening;
}

async function parse<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  let code = "error";
  let message = `The server answered ${response.status}.`;
  let retryable = false;
  try {
    const body = await response.json();
    code = body.code ?? code;
    message = body.message ?? message;
    retryable = Boolean(body.retryable);
  } catch {
    // Not our error envelope: a proxy or network layer answered.
  }
  throw new ApiError(response.status, code, message, retryable);
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response = await send(path, init);
  if (response.status === 401) {
    await openSession();
    response = await send(path, init);
  }
  return parse<T>(response);
}

function post<T>(path: string, body?: unknown, headers?: HeadersInit): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
    headers,
  });
}

export type Control =
  | { action: "pause" | "resume" | "reset" }
  | { action: "set_speed"; speed: number }
  | { action: "advance"; advance_ms: number };

export type EventFilter = {
  severity: ("info" | "warning" | "error")[];
  resourceId: string | null;
};

export const api = {
  session: () => request<Session>("/session"),
  catalogue: () => request<Catalogue>("/scenarios/presets"),
  topology: () => request<Topology>("/scenarios/topology"),
  createRun: (
    body: { preset_id: string } | { config: Record<string, unknown> } | { replay_id: string },
  ) =>
    post<Run>("/scenarios/runs", body),
  run: (id: string) => request<Run>(`/scenarios/runs/${id}`),
  control: (run: Run, control: Control) =>
    post<Run>(`/scenarios/runs/${run.scenario_run_id}/control`, {
      ...control,
      expected_revision: run.revision,
    }),
  series: (id: string) => request<SeriesResponse>(`/scenarios/runs/${id}/series`),
  latestEvents: (id: string, filter: EventFilter, count = 80) => {
    const query = new URLSearchParams({ latest: String(count) });
    for (const severity of filter.severity) query.append("severity", severity);
    if (filter.resourceId) query.set("resource_id", filter.resourceId);
    return request<RunEvents>(`/scenarios/runs/${id}/events?${query}`);
  },
  investigations: () => request<Investigation[]>("/investigations"),
  investigation: (id: string) => request<Investigation>(`/investigations/${id}`),
  ask: (question: string, scenarioRunId: string | null, key: string) =>
    post<Investigation>(
      "/investigations",
      { question, scenario_run_id: scenarioRunId },
      { "Idempotency-Key": key },
    ),
  cancel: (id: string) => post<Investigation>(`/investigations/${id}/cancel`),
  trace: (id: string) => request<Trace>(`/investigations/${id}/trace`),
  clear: (scope: ClearScope) => post<Cleared>("/session/clear", { scope }),
  search: (body: SearchBody) => post<SearchResponse>("/retrieval/search", body),
  evaluations: () => request<EvaluationRuns>("/evaluations"),
  evaluation: (name: string) =>
    request<EvaluationRun>(`/evaluations/${encodeURIComponent(name)}`),
  sources: () => request<Sources>("/knowledge/sources"),
  chunks: (sourceId: string) =>
    request<Chunks>(`/knowledge/chunks?source_id=${encodeURIComponent(sourceId)}`),
};

export function describe(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "The API did not answer. Check that it is running.";
}
