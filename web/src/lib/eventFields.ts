import { formatDuration, formatInt } from "./format";
import type { Tone } from "../components/ui";

export interface Field {
  key: string;
  label: string;
  value: string;
  tone?: Tone;
}

const LABELS: Record<string, string> = {
  proxy: "proxy",
  status: "statut",
  latency_ms: "latence",
  catalog_id: "catégorie",
  kind: "flux",
  page: "page",
  pages: "pages",
  items: "annonces",
  new: "nouvelles",
  updated: "mises à jour",
  interval_s: "intervalle",
  cooldown_s: "repos",
  consecutive_failures: "échecs",
  error: "erreur",
  groups: "groupes",
  duration_ms: "durée",
  price_from_cents: "de",
  price_to_cents: "à",
};

// Ordre d'affichage : ce qu'on cherche d'un coup d'œil d'abord.
const ORDER = ["status", "proxy", "latency_ms", "catalog_id", "kind", "error", "items", "new", "updated", "page", "pages", "interval_s", "cooldown_s", "consecutive_failures"];

function statusTone(v: unknown): Tone | undefined {
  const n = Number(v);
  if (!Number.isFinite(n)) return undefined;
  if (n >= 200 && n < 300) return "good";
  if (n === 429 || n === 403) return "warn";
  if (n >= 400) return "crit";
  return undefined;
}

function show(key: string, v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (key.endsWith("_ms")) return `${formatInt(v)} ms`;
    if (key.endsWith("_s")) return formatDuration(v);
    if (key.endsWith("_cents")) return `${formatInt(v / 100)} €`;
    if (key === "catalog_id") return `#${v}`;
    return formatInt(v);
  }
  if (typeof v === "string") return v;
  if (typeof v === "boolean") return v ? "oui" : "non";
  return JSON.stringify(v);
}

/** Champs `data` d'un événement, en libellés français lisibles, dans un ordre stable. */
export function eventFields(data: Record<string, unknown>): Field[] {
  const keys = Object.keys(data);
  keys.sort((a, b) => {
    const ia = ORDER.indexOf(a);
    const ib = ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });
  return keys.map((key) => ({
    key,
    label: LABELS[key] ?? key,
    value: show(key, data[key]),
    tone: key === "status" ? statusTone(data[key]) : key === "error" ? "crit" : undefined,
  }));
}
