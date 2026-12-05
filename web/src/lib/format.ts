// Formatage français. Les espaces fines insécables (U+202F) de Intl sont gardées.

const eur0 = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const eur2 = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const int = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
const dec1 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 1 });

/** Montant en centimes → « 13,00 € » ; « 13 € » si `round`. Rend « — » pour une valeur absente. */
export function formatCents(cents: number | null | undefined, opts: { round?: boolean } = {}): string {
  if (cents == null || !Number.isFinite(cents)) return "—";
  const euros = cents / 100;
  if (opts.round) return eur0.format(Math.round(euros));
  return eur2.format(euros);
}

export function formatInt(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return "—";
  return int.format(n);
}

export function formatDecimal(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return "—";
  return dec1.format(n);
}

/** 182340 → « 182,3 k » ; sert aux axes. */
export function formatCompact(n: number): string {
  return compact.format(n);
}

/** Ratio 0..1 → « 3,1 % ». */
export function formatPct(ratio: number | null | undefined, digits = 1): string {
  if (ratio == null || !Number.isFinite(ratio)) return "—";
  return `${(ratio * 100).toLocaleString("fr-FR", { minimumFractionDigits: digits, maximumFractionDigits: digits })} %`;
}

/** Écart d'un prix à la médiane : ratio 0,33 → « −67 % ». */
export function formatGap(ratio: number): string {
  const pct = Math.round((ratio - 1) * 100);
  if (pct === 0) return "0 %";
  return `${pct > 0 ? "+" : "−"}${Math.abs(pct)} %`;
}

/** Durée en secondes → « 45 s », « 4 min 05 s », « 2 h 10 min », « 3 j 4 h ». */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${String(s % 60).padStart(2, "0")} s`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} h ${String(m % 60).padStart(2, "0")} min`;
  return `${Math.floor(h / 24)} j ${h % 24} h`;
}

/** Temps relatif à `now` : « il y a 12 s », « dans 4 min 05 s ». */
export function formatRelative(isoDate: string | null | undefined, now: number): string {
  if (!isoDate) return "jamais";
  const t = Date.parse(isoDate);
  if (Number.isNaN(t)) return "—";
  const diff = (t - now) / 1000;
  if (Math.abs(diff) < 1) return "à l'instant";
  return diff < 0 ? `il y a ${formatDuration(-diff)}` : `dans ${formatDuration(diff)}`;
}

const timeFmt = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const hmFmt = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
const dateFmt = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short" });
const dateTimeFmt = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const formatTime = (isoDate: string) => timeFmt.format(new Date(isoDate));
export const formatHourMinute = (isoDate: string) => hmFmt.format(new Date(isoDate));
export const formatDay = (isoDate: string) => dateFmt.format(new Date(isoDate));
export const formatDateTime = (isoDate: string) => dateTimeFmt.format(new Date(isoDate));

/** Millisecondes d'un horodatage ISO, pour le flux Live (« 16:10:00.123 »). */
export function formatTimeMs(isoDate: string): string {
  const d = new Date(isoDate);
  return `${timeFmt.format(d)}.${String(d.getMilliseconds()).padStart(3, "0")}`;
}

/** Deux derniers niveaux d'un chemin de catégorie (« Hommes > Chaussures > Baskets » → « Chaussures › Baskets »). */
export function shortPath(path: string | null | undefined): string {
  if (!path) return "—";
  return path.split(" > ").slice(-2).join(" › ");
}
