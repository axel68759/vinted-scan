import type { Api, LogEvent, StreamStatus } from "./types";

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Params = Record<string, string | number | boolean | undefined | null>;

/** Construit `/api/<path>?…` en omettant les paramètres vides. */
export function buildUrl(path: string, params: Params = {}): string {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    search.set(k, String(v));
  }
  const qs = search.toString();
  return `/api/${path}${qs ? `?${qs}` : ""}`;
}

async function getJson<T>(path: string, params?: Params): Promise<T> {
  const res = await fetch(buildUrl(path, params), { headers: { Accept: "application/json" } });
  if (!res.ok) throw new ApiError(res.status, `${res.status} sur /api/${path}`);
  return (await res.json()) as T;
}

/** Client réel : fetch typé vers l'API FastAPI (même origine, pas de CORS). */
export const httpApi: Api = {
  overview: () => getJson("overview"),
  metrics: (window, bucket) => getJson("metrics", { window, bucket }),
  events: (q = {}) => getJson("events", { ...q }),
  proxies: () => getJson("proxies"),
  coverage: (q = {}) => getJson("coverage", { ...q }),
  market: (q = {}) => getJson("market", { ...q }),
  deals: (q = {}) => getJson("deals", { ...q }),
  items: (q = {}) => getJson("items", { ...q }),
  catalogs: () => getJson("catalogs"),
  stream(onEvent, onStatus) {
    const setStatus = (s: StreamStatus) => onStatus?.(s);
    setStatus("connecting");
    const es = new EventSource(buildUrl("events/stream"));
    es.addEventListener("open", () => setStatus("open"));
    // EventSource se reconnecte seul (en-tête Last-Event-ID) ; on signale juste l'état.
    es.addEventListener("error", () => setStatus(es.readyState === EventSource.CLOSED ? "error" : "connecting"));
    es.addEventListener("log", (msg) => {
      try {
        const e = JSON.parse((msg as MessageEvent<string>).data) as LogEvent;
        onEvent(e);
      } catch {
        // ligne illisible : ignorée
      }
    });
    return () => es.close();
  },
};
