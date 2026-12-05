import { formatCents, formatCompact, formatInt } from "../lib/format";

export interface RankedRow {
  key: string | number;
  label: string;
  hint?: string;
  n: number;
  median_cents: number;
}

/**
 * Classement en barres horizontales, écrit comme un tableau : chaque valeur reste lisible
 * sans survol (nom, barre, volume en bout de barre, prix médian en colonne).
 */
export function RankedBars({ rows, color, caption }: { rows: RankedRow[]; color: string; caption: string }) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  return (
    <table className="ranked">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr>
          <th scope="col">Nom</th>
          <th scope="col">Volume</th>
          <th scope="col" className="num">
            Prix médian
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} title={`${r.hint ?? r.label} : ${formatInt(r.n)} annonces, médiane ${formatCents(r.median_cents)}`}>
            <th scope="row" className="ranked-label">
              {r.label}
            </th>
            <td className="ranked-bar-cell">
              <span className="ranked-bar" style={{ width: `${(r.n / max) * 100}%`, background: color }} />
              <span className="ranked-value">{formatCompact(r.n)}</span>
            </td>
            <td className="num">{formatCents(r.median_cents, { round: true })}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
