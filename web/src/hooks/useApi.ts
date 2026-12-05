import { useEffect, useEffectEvent, useState } from "react";

export interface ApiState<T> {
  /** Dernières données reçues (gardées pendant un rechargement : pas de saut de mise en page). */
  data: T | undefined;
  error: string | null;
  /** Vrai tant que la requête de la clé courante n'a pas répondu. */
  loading: boolean;
}

function message(e: unknown): string {
  if (e instanceof Error) return e.message;
  return String(e);
}

/**
 * Charge `load()` à chaque changement de `key`, puis toutes les `refreshMs` si fourni.
 * `key` résume les paramètres de la requête (ex. JSON des filtres).
 */
export function useApi<T>(load: () => Promise<T>, key: string, refreshMs?: number): ApiState<T> {
  const [state, setState] = useState<{ key: string | null; data?: T; error: string | null }>({ key: null, error: null });
  const run = useEffectEvent(() => load());

  useEffect(() => {
    let alive = true;
    const tick = () => {
      run().then(
        (data) => alive && setState({ key, data, error: null }),
        (e: unknown) => alive && setState((s) => ({ key, data: s.data, error: message(e) })),
      );
    };
    tick();
    const timer = refreshMs ? setInterval(tick, refreshMs) : undefined;
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
    };
  }, [key, refreshMs]);

  return { data: state.data, error: state.key === key ? state.error : null, loading: state.key !== key };
}
