import type { TooltipProps } from "recharts";

interface Row {
  name: string;
  value: string;
  color: string;
}

/**
 * Infobulle commune : la valeur d'abord (forte), le nom ensuite, une courte ligne de couleur
 * pour l'identité. Le texte passe par React (pas d'innerHTML).
 */
export function ChartTooltip({
  active,
  payload,
  label,
  formatLabel,
  formatValue,
}: TooltipProps<number, string> & {
  formatLabel?: (label: unknown) => string;
  formatValue?: (value: number, name: string) => string;
}) {
  if (!active || !payload?.length) return null;
  const rows: Row[] = payload.map((p) => ({
    name: String(p.name ?? ""),
    value: formatValue ? formatValue(Number(p.value), String(p.name)) : String(p.value),
    color: String(p.color ?? (p.payload as { fill?: string } | undefined)?.fill ?? "currentColor"),
  }));
  return (
    <div className="chart-tooltip">
      {label != null && <div className="chart-tooltip-label">{formatLabel ? formatLabel(label) : String(label)}</div>}
      {rows.map((r) => (
        <div className="chart-tooltip-row" key={r.name}>
          <span className="chart-tooltip-key" style={{ background: r.color }} aria-hidden="true" />
          <strong>{r.value}</strong>
          <span>{r.name}</span>
        </div>
      ))}
    </div>
  );
}
