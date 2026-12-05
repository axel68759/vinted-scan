export type ThemeId = "a" | "b" | "c";

export const THEME_IDS: ThemeId[] = ["a", "b", "c"];

export interface ChartColors {
  /** Palette catégorielle, ordre fixe validé par validate_palette.js (skill dataviz). */
  series: [string, string, string, string, string];
  surface: string;
  grid: string;
  axis: string;
  text: string;
  text2: string;
}

export interface ThemeDef {
  id: ThemeId;
  name: string;
  hint: string;
  chart: ChartColors;
}

// Clair : #0891b2 cyan, #7c3aed violet, #ea580c orange, #2563eb bleu, #db2777 magenta.
// Validé contre #ffffff (B) et #f4f6f9 (A, carte composée sur le fond) : CVD adjacent ΔE ≥ 15,0, vision normale ≥ 24,5, contraste ≥ 3:1.
const LIGHT_SERIES: ChartColors["series"] = ["#0891b2", "#7c3aed", "#ea580c", "#2563eb", "#db2777"];
// Sombre : mêmes teintes, re-étagées pour le fond sombre (bande L 0,48–0,70).
const DARK_SERIES: ChartColors["series"] = ["#0aa3bf", "#8b5cf6", "#e8691c", "#3b82f6", "#ec4899"];

export const THEMES: Record<ThemeId, ThemeDef> = {
  a: {
    id: "a",
    name: "Verre",
    hint: "Verre clair, gris-bleu",
    chart: { series: LIGHT_SERIES, surface: "#f4f6f9", grid: "#e3e8ef", axis: "#c3cad6", text: "#141a26", text2: "#4f596b" },
  },
  b: {
    id: "b",
    name: "Console",
    hint: "Clair et dense",
    chart: { series: LIGHT_SERIES, surface: "#ffffff", grid: "#e8eaee", axis: "#c4c8d0", text: "#151821", text2: "#535a68" },
  },
  c: {
    id: "c",
    name: "Nuit",
    hint: "Sombre",
    chart: { series: DARK_SERIES, surface: "#141822", grid: "#262d3a", axis: "#3a4352", text: "#e8ecf3", text2: "#9ba5b6" },
  },
};

/** Rôles fixes des séries, pour que la couleur suive l'entité sur toutes les pages. */
export const SERIES_ROLE = {
  requests: 0,
  itemsNew: 1,
  prices: 3,
} as const;

/** Ordre et couleur des résultats de requêtes (donut, barres empilées). */
export const OUTCOMES = [
  { key: "ok", label: "Succès (200)", slot: 0 },
  { key: "http_429", label: "Trop de requêtes (429)", slot: 1 },
  { key: "http_403", label: "Bloqué (403)", slot: 2 },
  { key: "http_other", label: "Autres HTTP", slot: 3 },
  { key: "net_errors", label: "Réseau", slot: 4 },
] as const;
