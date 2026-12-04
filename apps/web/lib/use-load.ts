"use client";

import { useEffect, useState } from "react";
import { describe } from "@/lib/api";

type Loaded<T> = { key: string; data?: T; problem?: string };

/** Load something whenever `key` changes. A null key loads nothing. */
export function useLoad<T>(key: string | null, load: () => Promise<T>) {
  const [state, setState] = useState<Loaded<T>>({ key: "" });

  useEffect(() => {
    if (key === null) return;
    let stale = false;
    load().then(
      (data) => {
        if (!stale) setState({ key, data });
      },
      (error) => {
        if (!stale) setState({ key, problem: describe(error) });
      },
    );
    return () => {
      stale = true;
    };
    // `load` is a fresh closure on every render; `key` says when its result would differ.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const current = key !== null && state.key === key;
  return {
    data: current ? state.data : undefined,
    problem: current ? state.problem : undefined,
    loading: key !== null && !current,
    /** The previous result, kept on screen while a refresh is in flight. */
    last: state.data,
  };
}
