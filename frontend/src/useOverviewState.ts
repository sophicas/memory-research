import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

// One small set of controls per history entry. Back/Forward restore the view,
// while a new Overview visit starts fresh. Never cache responses or DOM nodes.
const visits = new Map<string, Map<string, string | boolean | number | string[]>>();

export function useOverviewState<T extends string | boolean | number | string[]>(field: string, initial: T) {
  const { key } = useLocation();
  const [value, setValue] = useState<T>(() => (visits.get(key)?.get(field) as T | undefined) ?? initial);
  useEffect(() => {
    const controls = visits.get(key) ?? new Map();
    controls.set(field, value);
    visits.delete(key);
    visits.set(key, controls);
    if (visits.size > 20) visits.delete(visits.keys().next().value!);
  }, [key, field, value]);
  return [value, setValue] as const;
}
