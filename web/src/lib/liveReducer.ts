import type { LogEvent, LogLevel } from "../api/types";

export const LIVE_MAX = 1000;

export interface LiveState {
  /** Lignes affichées, de la plus ancienne à la plus récente, au plus `max`. */
  lines: LogEvent[];
  /** Reçues pendant la pause, pas encore affichées (au plus `max`). */
  pending: LogEvent[];
  paused: boolean;
  /** Plus grand id vu : sert à ignorer les doublons (rejeu après reconnexion, historique). */
  lastId: number;
  /** Lignes jetées faute de place depuis le début (pour l'afficher honnêtement). */
  dropped: number;
  max: number;
}

export type LiveAction =
  | { type: "seed"; events: LogEvent[] } // historique de GET /api/events (du plus récent au plus ancien)
  | { type: "receive"; events: LogEvent[] } // lot reçu du flux, dans l'ordre d'arrivée
  | { type: "pause" }
  | { type: "resume" }
  | { type: "clear" };

export function initialLiveState(max = LIVE_MAX): LiveState {
  return { lines: [], pending: [], paused: false, lastId: 0, dropped: 0, max };
}

function capped(xs: LogEvent[], max: number): [LogEvent[], number] {
  return xs.length > max ? [xs.slice(xs.length - max), xs.length - max] : [xs, 0];
}

function fresh(events: LogEvent[], lastId: number): LogEvent[] {
  const out: LogEvent[] = [];
  let last = lastId;
  for (const e of events) {
    if (e.id > last) {
      out.push(e);
      last = e.id;
    }
  }
  return out;
}

export function liveReducer(state: LiveState, action: LiveAction): LiveState {
  switch (action.type) {
    case "seed": {
      const ordered = [...action.events].sort((a, b) => a.id - b.id);
      const known = new Set([...state.lines, ...state.pending].map((l) => l.id));
      const older = ordered.filter((e) => !known.has(e.id) && e.id <= state.lastId);
      const newer = fresh(ordered, state.lastId);
      const merged = [...older, ...state.lines, ...newer].sort((a, b) => a.id - b.id);
      const [lines, dropped] = capped(merged, state.max);
      const lastId = Math.max(state.lastId, ...newer.map((e) => e.id));
      return { ...state, lines, lastId, dropped: state.dropped + dropped };
    }
    case "receive": {
      const add = fresh(action.events, state.lastId);
      if (!add.length) return state;
      const lastId = add[add.length - 1].id;
      if (state.paused) {
        const [pending, dropped] = capped([...state.pending, ...add], state.max);
        return { ...state, pending, lastId, dropped: state.dropped + dropped };
      }
      const [lines, dropped] = capped([...state.lines, ...add], state.max);
      return { ...state, lines, lastId, dropped: state.dropped + dropped };
    }
    case "pause":
      return state.paused ? state : { ...state, paused: true };
    case "resume": {
      if (!state.paused) return state;
      const [lines, dropped] = capped([...state.lines, ...state.pending], state.max);
      return { ...state, paused: false, pending: [], lines, dropped: state.dropped + dropped };
    }
    case "clear":
      return { ...state, lines: [], pending: [] };
  }
}

export const LEVELS: LogLevel[] = ["debug", "info", "warning", "error", "critical"];
const RANK: Record<LogLevel, number> = { debug: 0, info: 1, warning: 2, error: 3, critical: 4 };

export interface LiveFilter {
  /** Niveau minimum affiché. */
  minLevel: LogLevel;
  /** Composants affichés ; vide = tous. */
  components: ReadonlySet<string>;
  /** Texte cherché dans l'événement et les données. */
  text: string;
}

export function matchesFilter(e: LogEvent, f: LiveFilter): boolean {
  if ((RANK[e.level] ?? 0) < RANK[f.minLevel]) return false;
  if (f.components.size > 0 && !f.components.has(e.component)) return false;
  if (f.text) {
    const needle = f.text.toLowerCase();
    if (!e.event.toLowerCase().includes(needle) && !JSON.stringify(e.data).toLowerCase().includes(needle)) return false;
  }
  return true;
}
