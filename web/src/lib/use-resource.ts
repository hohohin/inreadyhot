"use client";

import { useEffect, useReducer, useState } from "react";
import { errorText } from "./display";

// Only the current request may publish data, including when filters change mid-request.
export function useResource<T>(load: (() => Promise<T>) | null) {
  const [version, reload] = useReducer((n: number) => n + 1, 0);
  const [result, setResult] = useState<{ load: typeof load; version: number; data?: T; error?: string }>();
  useEffect(() => {
    if (!load) return;
    let current = true;
    load().then(
      (data) => {
        if (current) setResult({ load, version, data });
      },
      (error) => {
        if (current) setResult({ load, version, error: errorText(error) });
      },
    );
    return () => {
      current = false;
    };
  }, [load, version]);
  const current = result?.load === load && result?.version === version ? result : undefined;
  function update(transform: (data: T) => T) {
    setResult((previous) =>
      previous?.load === load && previous.version === version && previous.data !== undefined
        ? { ...previous, data: transform(previous.data) }
        : previous,
    );
  }
  return { data: current?.data, error: current?.error, loading: !!load && !current, reload, update };
}
