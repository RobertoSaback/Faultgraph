"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  api,
  ApiError,
  describe,
  openSession,
  type Catalogue,
  type ClearScope,
  type Control,
  type Investigation,
  type Run,
  type Series,
  type Session,
  type Topology,
} from "@/lib/api";
import { stageLine, TERMINAL } from "@/lib/stages";

const RUN_KEY = "faultgraph.run";
const POLL_MS = 1000;

type Sandbox = {
  /** `loading` until the first answer from the API; `down` if it never came. */
  phase: "loading" | "ready" | "down";
  session: Session | null;
  topology: Topology | null;
  catalogue: Catalogue | null;
  run: Run | null;
  series: Series[];
  busy: boolean;
  notice: string | null;
  selected: string | null;
  select: (resourceId: string | null) => void;
  start: (
    body: { preset_id: string } | { config: Record<string, unknown> } | { replay_id: string },
  ) => Promise<boolean>;
  control: (control: Control) => Promise<void>;
  dismiss: () => void;
  /** Delete what this session stored. Resolves to a message when it could not be done. */
  clear: (scope: ClearScope) => Promise<string | null>;
  /** Grows by one each time data is cleared, so that lists know to load again. */
  clearedCount: number;
};

export type Stage = { seq: number; line: string };
export type Entry = { view: Investigation; stages: Stage[] };

type Chat = {
  entries: Entry[];
  asking: boolean;
  problem: string | null;
  open: boolean;
  setOpen: (open: boolean) => void;
  ask: (question: string) => Promise<boolean>;
  cancel: (investigationId: string) => Promise<void>;
  shown: { investigationId: string; evidenceId: string } | null;
  show: (investigationId: string, evidenceId: string) => void;
  hide: () => void;
};

const SandboxContext = createContext<Sandbox | null>(null);
const ChatContext = createContext<Chat | null>(null);

export function useSandbox(): Sandbox {
  const value = useContext(SandboxContext);
  if (!value) throw new Error("useSandbox outside AppState");
  return value;
}

export function useChat(): Chat {
  const value = useContext(ChatContext);
  if (!value) throw new Error("useChat outside AppState");
  return value;
}

export function AppState({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Sandbox["phase"]>("loading");
  const [session, setSession] = useState<Session | null>(null);
  const [topology, setTopology] = useState<Topology | null>(null);
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [loaded, setLoaded] = useState<{ runId: string; series: Series[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [selected, select] = useState<string | null>(null);

  const [entries, setEntries] = useState<Entry[]>([]);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<Chat["shown"]>(null);
  const [clearedCount, setClearedCount] = useState(0);

  const runRef = useRef<Run | null>(null);
  const streams = useRef(new Map<string, () => void>());

  useEffect(() => {
    runRef.current = run;
  }, [run]);

  const adopt = useCallback((next: Run | null) => {
    setRun(next);
    if (next) localStorage.setItem(RUN_KEY, next.scenario_run_id);
    else localStorage.removeItem(RUN_KEY);
  }, []);

  const refreshSession = useCallback(() => {
    api.session().then(setSession, () => undefined);
  }, []);

  const patch = useCallback((id: string, change: (entry: Entry) => Entry) => {
    setEntries((current) =>
      current.map((entry) => (entry.view.investigation_id === id ? change(entry) : entry)),
    );
  }, []);

  /** Follow one Investigation over its event stream until it reaches a terminal state. */
  const follow = useCallback(
    (view: Investigation) => {
      const id = view.investigation_id;
      if (streams.current.has(id) || view.is_terminal) return;
      const source = new EventSource(view.events_url);
      let poll: ReturnType<typeof setInterval> | undefined;

      const stop = () => {
        source.close();
        if (poll) clearInterval(poll);
        streams.current.delete(id);
      };
      const settle = async () => {
        stop();
        try {
          const final = await api.investigation(id);
          patch(id, (entry) => ({ ...entry, view: final }));
        } catch {
          // The next reload shows the stored answer.
        }
        refreshSession();
      };

      source.addEventListener("investigation.started", () => {
        patch(id, (entry) => ({ ...entry, view: { ...entry.view, status: "running" } }));
      });
      source.addEventListener("stage.completed", (message) => {
        const data = JSON.parse((message as MessageEvent<string>).data);
        patch(id, (entry) =>
          entry.stages.some((stage) => stage.seq === data.seq)
            ? entry
            : {
                ...entry,
                stages: [...entry.stages, { seq: data.seq, line: stageLine(data.stage, data) }],
              },
        );
      });
      for (const type of ["completed", "failed", "cancelled"]) {
        source.addEventListener(`investigation.${type}`, settle);
      }
      source.onerror = () => {
        // The browser reconnects by itself and resumes from the last event it saw.
        // If it gave up, fall back to asking for the status.
        if (source.readyState !== EventSource.CLOSED || poll) return;
        poll = setInterval(async () => {
          try {
            const current = await api.investigation(id);
            if (TERMINAL.has(current.status)) await settle();
          } catch {
            // keep trying
          }
        }, 2000);
      };
      streams.current.set(id, stop);
    },
    [patch, refreshSession],
  );

  // First contact: a session, the fixed inventory, then whatever this session already has.
  useEffect(() => {
    let gone = false;
    const active = streams.current;
    (async () => {
      try {
        const [first, inventory, presets] = await Promise.all([
          openSession(),
          api.topology(),
          api.catalogue(),
        ]);
        if (gone) return;
        setSession(first);
        setTopology(inventory);
        setCatalogue(presets);
        setPhase("ready");
      } catch {
        if (!gone) setPhase("down");
        return;
      }
      const stored = localStorage.getItem(RUN_KEY);
      if (stored) {
        try {
          const existing = await api.run(stored);
          if (!gone) setRun(existing);
        } catch {
          localStorage.removeItem(RUN_KEY);
        }
      }
      try {
        const recent = (await api.investigations()).slice(0, 6).reverse();
        const views = await Promise.all(
          recent.map((item) => api.investigation(item.investigation_id)),
        );
        if (gone) return;
        setEntries(views.map((view) => ({ view, stages: [] })));
        views.forEach(follow);
      } catch {
        // The chat simply starts empty.
      }
    })();
    return () => {
      gone = true;
      active.forEach((stop) => stop());
    };
  }, [follow]);

  const runId = run?.scenario_run_id ?? null;
  const running = run?.status === "running";

  // The clock lives on the server. While it runs, ask where it is once a second.
  useEffect(() => {
    if (!runId || !running) return;
    const timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        const next = await api.run(runId);
        setRun((current) =>
          current && current.scenario_run_id === runId && next.revision >= current.revision
            ? next
            : current,
        );
      } catch {
        // A missed tick is harmless.
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [runId, running]);

  // Metrics arrive once per period, so they are fetched once per period.
  const period = run ? Math.floor(run.virtual_now_ms / (run.metric_period_s * 1000)) : -1;
  useEffect(() => {
    if (!runId) return;
    let stale = false;
    api.series(runId).then(
      (response) => {
        if (!stale) setLoaded({ runId, series: response.series });
      },
      () => undefined,
    );
    return () => {
      stale = true;
    };
  }, [runId, period]);

  const start = useCallback<Sandbox["start"]>(
    async (body) => {
      setBusy(true);
      setNotice(null);
      try {
        adopt(await api.createRun(body));
        select(null);
        refreshSession();
        return true;
      } catch (error) {
        setNotice(describe(error));
        return false;
      } finally {
        setBusy(false);
      }
    },
    [adopt, refreshSession],
  );

  const control = useCallback<Sandbox["control"]>(
    async (change) => {
      const current = runRef.current;
      if (!current) return;
      setBusy(true);
      setNotice(null);
      try {
        adopt(await api.control(current, change));
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) {
          // Someone else moved the run first (another tab). Show where it is now.
          try {
            adopt(await api.run(current.scenario_run_id));
          } catch {
            adopt(null);
          }
          setNotice("The scenario changed in the meantime. Check its state and try again.");
        } else {
          setNotice(describe(error));
        }
      } finally {
        setBusy(false);
      }
    },
    [adopt],
  );

  const ask = useCallback<Chat["ask"]>(
    async (question) => {
      setAsking(true);
      setProblem(null);
      try {
        const current = runRef.current;
        const scope =
          current && current.status !== "cancelled" ? current.scenario_run_id : null;
        const view = await api.ask(question, scope, crypto.randomUUID());
        setEntries((existing) => [...existing, { view, stages: [] }]);
        follow(view);
        refreshSession();
        return true;
      } catch (error) {
        setProblem(describe(error));
        return false;
      } finally {
        setAsking(false);
      }
    },
    [follow, refreshSession],
  );

  const cancel = useCallback<Chat["cancel"]>(
    async (id) => {
      try {
        const view = await api.cancel(id);
        patch(id, (entry) => ({ ...entry, view }));
      } catch (error) {
        setProblem(describe(error));
      }
    },
    [patch],
  );

  const clear = useCallback<Sandbox["clear"]>(
    async (scope) => {
      try {
        await api.clear(scope);
      } catch (error) {
        return describe(error);
      }
      if (scope !== "scenario_runs") {
        streams.current.forEach((stop) => stop());
        setEntries([]);
        setShown(null);
        setProblem(null);
      }
      if (scope !== "investigations") {
        adopt(null);
        setLoaded(null);
        select(null);
      }
      setClearedCount((count) => count + 1);
      refreshSession();
      return null;
    },
    [adopt, refreshSession],
  );

  const series = useMemo(
    () => (loaded && loaded.runId === runId ? loaded.series : []),
    [loaded, runId],
  );

  const sandbox = useMemo<Sandbox>(
    () => ({
      phase,
      session,
      topology,
      catalogue,
      run,
      series,
      busy,
      notice,
      selected,
      select,
      start,
      control,
      dismiss: () => setNotice(null),
      clear,
      clearedCount,
    }),
    [
      phase,
      session,
      topology,
      catalogue,
      run,
      series,
      busy,
      notice,
      selected,
      start,
      control,
      clear,
      clearedCount,
    ],
  );

  const chat = useMemo<Chat>(
    () => ({
      entries,
      asking,
      problem,
      open,
      setOpen,
      ask,
      cancel,
      shown,
      show: (investigationId, evidenceId) => setShown({ investigationId, evidenceId }),
      hide: () => setShown(null),
    }),
    [entries, asking, problem, open, ask, cancel, shown],
  );

  return (
    <SandboxContext.Provider value={sandbox}>
      <ChatContext.Provider value={chat}>{children}</ChatContext.Provider>
    </SandboxContext.Provider>
  );
}
