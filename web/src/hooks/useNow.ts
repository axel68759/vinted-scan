import { useEffect, useState } from "react";

/** Horloge qui se met à jour toutes les `intervalMs` (comptes à rebours, « il y a 12 s »). */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}
