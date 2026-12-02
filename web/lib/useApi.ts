"use client";

import { useEffect, useState } from "react";
import { ApiError, apiFetch } from "./api";

type State<T> = { data: T | null; error: string | null; loaded: boolean };

export function useApi<T>(path: string) {
  const [state, setState] = useState<State<T>>({ data: null, error: null, loaded: false });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let stale = false;
    apiFetch<T>(path)
      .then((data) => {
        if (!stale) setState({ data, error: null, loaded: true });
      })
      .catch((error: unknown) => {
        if (stale) return;
        const message = error instanceof ApiError ? error.detail : "불러오지 못했어요.";
        setState({ data: null, error: message, loaded: true });
      });
    return () => {
      stale = true;
    };
  }, [path, tick]);

  return { ...state, loading: !state.loaded, reload: () => setTick((t) => t + 1) };
}
