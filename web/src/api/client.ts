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
  platforms: () => getJson("platforms"),
  overview: (platform) => getJson("overview", { platform }),
  metrics: (window, bucket, platform) => getJson("metrics", { window, bucket, platform }),
  events: (q = {}) => getJson("events", { ...q }),
  proxies: (platform) => getJson("proxies", { platform }),
  coverage: (q = {}) => getJson("coverage", { ...q }),
  market: (q = {}) => getJson("market", { ...q }),
  deals: (q = {}) => getJson("deals", { ...q }),
  items: (q = {}) => getJson("items", { ...q }),
  catalogs: (platform) => getJson("catalogs", { platform }),
  stream(onEvent, onStatus, lastId, platform) {
    const setStatus = (s: StreamStatus) => onStatus?.(s);
    let seen = lastId ?? null;
    let es: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let delay = 1000;
    let stopped = false;

    const open = () => {
      setStatus("connecting");
      // Reprise après le dernier id vu (historique, puis flux) : rien ne se perd entre les deux.
      es = new EventSource(buildUrl("events/stream", { last_id: seen, platform }));
      es.addEventListener("open", () => {
        delay = 1000;
        setStatus("open");
      });
      es.addEventListener("error", () => {
        if (!es || es.readyState !== EventSource.CLOSED) {
          // Reconnexion native du navigateur, avec l'en-tête Last-Event-ID.
          setStatus("connecting");
          return;
        }
        // Fermé pour de bon (502 pendant un redémarrage…) : on rouvre nous-mêmes, avec backoff.
        setStatus("error");
        es = null;
        if (!stopped) {
          retry = setTimeout(open, delay);
          delay = Math.min(delay * 2, 30_000);
        }
      });
      es.addEventListener("log", (msg) => {
        try {
          const e = JSON.parse((msg as MessageEvent<string>).data) as LogEvent;
          if (typeof e.id === "number" && (seen === null || e.id > seen)) seen = e.id;
          onEvent(e);
        } catch {
          // ligne illisible : ignorée
        }
      });
      // Le ping porte l'id vu par le serveur (ids des autres plateformes compris, en vue
      // filtrée) : une réouverture repart de là, pas du dernier log reçu.
      es.addEventListener("ping", (msg) => {
        const id = Number((msg as MessageEvent<string>).lastEventId);
        if (Number.isSafeInteger(id) && id > 0 && (seen === null || id > seen)) seen = id;
      });
    };
    open();
    return () => {
      stopped = true;
      if (retry) clearTimeout(retry);
      es?.close();
    };
  },
};
