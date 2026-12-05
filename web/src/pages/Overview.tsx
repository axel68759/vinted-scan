import { useState } from "react";
import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, Network, PackagePlus, Tags, TriangleAlert } from "lucide-react";
import { api, type MetricBucket, type MetricsWindow, type Overview } from "../api";
import { useApi } from "../hooks/useApi";
import { useNow } from "../hooks/useNow";
import { Card, Kpi, LoadState, PageHeader, Status, type Tone } from "../components/ui";
import { ChartTooltip } from "../components/ChartTooltip";
import { Segmented } from "../components/Segmented";
import { useTheme } from "../theme/ThemeContext";
import { OUTCOMES, SERIES_ROLE } from "../theme/themes";
import { formatCompact, formatDateTime, formatDay, formatDecimal, formatDuration, formatHourMinute, formatInt, formatPct, formatRelative } from "../lib/format";

const WINDOWS: { value: MetricsWindow; label: string; bucket: number }[] = [
  { value: "1h", label: "1 h", bucket: 1 },
  { value: "24h", label: "24 h", bucket: 5 },
  { value: "7d", label: "7 j", bucket: 60 },
];

function errorTone(rate: number): Tone {
  if (rate >= 0.15) return "crit";
  if (rate >= 0.05) return "warn";
  return "good";
}

export function OverviewPage() {
  const [win, setWin] = useState<MetricsWindow>("24h");
  const bucket = WINDOWS.find((w) => w.value === win)!.bucket;
  const ov = useApi(() => api.overview(), "overview", 10_000);
  const metrics = useApi(() => api.metrics(win, bucket), `metrics-${win}`, 60_000);

  return (
    <>
      <PageHeader
        title="Vue d'ensemble"
        subtitle="Santé du scraper et débit de collecte, mis à jour toutes les 10 s."
        actions={<Segmented label="Fenêtre des courbes" options={WINDOWS} value={win} onChange={setWin} />}
      />
      {!ov.data ? (
        <LoadState error={ov.error} />
      ) : (
        <OverviewBody ov={ov.data} metrics={metrics.data} metricsLoading={metrics.loading} win={win} bucket={bucket} />
      )}
    </>
  );
}

function OverviewBody({ ov, metrics, metricsLoading, win, bucket }: { ov: Overview; metrics?: MetricBucket[]; metricsLoading: boolean; win: MetricsWindow; bucket: number }) {
  const errRate = ov.requests.error_rate_1h;
  const proxiesTone: Tone = ov.proxies.healthy === ov.proxies.total ? "good" : ov.proxies.healthy >= ov.proxies.total / 2 ? "warn" : "crit";
  return (
    <div className="stack">
      <div className="kpi-row">
        <Kpi label="Annonces en base" icon={<Tags size={16} aria-hidden="true" />} value={formatInt(ov.items.total)} sub={`${formatInt(ov.items.last_24h)} vues sur 24 h`} />
        <Kpi label="Nouvelles / heure" icon={<PackagePlus size={16} aria-hidden="true" />} value={formatInt(ov.items.last_hour)} sub="sur la dernière heure" />
        <Kpi label="Requêtes / min" icon={<Activity size={16} aria-hidden="true" />} value={formatDecimal(ov.requests.per_min)} sub={`${formatInt(ov.requests.last_hour)} sur 1 h`} />
        <Kpi
          label="Taux d'erreur"
          icon={<TriangleAlert size={16} aria-hidden="true" />}
          value={formatPct(errRate)}
          tone={errorTone(errRate)}
          sub={<Status tone={errorTone(errRate)}>{errRate >= 0.05 ? "Élevé" : "Normal"} sur 1 h</Status>}
        />
        <Kpi
          label="Proxies sains"
          icon={<Network size={16} aria-hidden="true" />}
          value={
            <>
              {ov.proxies.healthy}
              <span className="kpi-of"> / {ov.proxies.total}</span>
            </>
          }
          tone={proxiesTone}
          sub={<Status tone={proxiesTone}>{ov.proxies.total - ov.proxies.healthy} en repos</Status>}
        />
      </div>

      <div className="grid-2-1">
        <Card title="Débit" subtitle={`Pas de ${bucket} min, ${WINDOWS.find((w) => w.value === win)!.label} glissantes`} dim={metricsLoading}>
          {metrics ? <Throughput data={metrics} win={win} /> : <LoadState />}
        </Card>
        <Card title="Résultats des requêtes" subtitle="Dernière heure">
          <OutcomesDonut outcomes={ov.requests.outcomes_1h} />
        </Card>
      </div>

      <div className="grid-3">
        <ScraperCard ov={ov} />
        <Card title="Couverture" subtitle="Catégories feuilles suivies">
          <dl className="facts">
            <div>
              <dt>Feuilles</dt>
              <dd>{formatInt(ov.coverage.leaves)}</dd>
            </div>
            <div>
              <dt>Passées sur 24 h</dt>
              <dd>{formatPct(ov.coverage.polled_24h / Math.max(1, ov.coverage.leaves), 0)}</dd>
            </div>
            <div>
              <dt>En retard</dt>
              <dd>
                <Status tone={ov.coverage.overdue > 0 ? "warn" : "good"}>{formatInt(ov.coverage.overdue)}</Status>
              </dd>
            </div>
          </dl>
        </Card>
        <Card title="Rattrapage" subtitle="Tranches de prix de l'historique">
          <dl className="facts">
            <div>
              <dt>À faire</dt>
              <dd>{formatInt(ov.backfill.pending)}</dd>
            </div>
            <div>
              <dt>Faites</dt>
              <dd>{formatInt(ov.backfill.done)}</dd>
            </div>
            <div>
              <dt>Redécoupées</dt>
              <dd>{formatInt(ov.backfill.split)}</dd>
            </div>
          </dl>
        </Card>
      </div>
    </div>
  );
}

function ScraperCard({ ov }: { ov: Overview }) {
  const now = useNow(1000);
  const beatAge = (now - Date.parse(ov.scraper.last_beat_at)) / 1000;
  const alive = ov.scraper.healthy && beatAge < 60;
  return (
    <Card title="Scraper" subtitle={`Version ${ov.scraper.version}`}>
      <dl className="facts">
        <div>
          <dt>État</dt>
          <dd>
            <Status tone={alive ? "good" : "crit"}>{alive ? "Vivant" : "Silencieux"}</Status>
          </dd>
        </div>
        <div>
          <dt>Dernier battement</dt>
          <dd>{formatRelative(ov.scraper.last_beat_at, now)}</dd>
        </div>
        <div>
          <dt>En marche depuis</dt>
          <dd title={formatDateTime(ov.scraper.started_at)}>{formatDuration((now - Date.parse(ov.scraper.started_at)) / 1000)}</dd>
        </div>
      </dl>
    </Card>
  );
}

function Throughput({ data, win }: { data: MetricBucket[]; win: MetricsWindow }) {
  const { theme } = useTheme();
  const c = theme.chart;
  const tick = win === "7d" ? formatDay : formatHourMinute;
  const series = [
    { key: "requests", name: "Requêtes", color: c.series[SERIES_ROLE.requests] },
    { key: "items_new", name: "Nouvelles annonces", color: c.series[SERIES_ROLE.itemsNew] },
  ] as const;
  // Deux mesures d'échelles différentes : deux graphiques alignés (petits multiples), jamais deux axes.
  return (
    <div className="multiples">
      {series.map((s, i) => {
        const last = data[data.length - 1]?.[s.key] ?? 0;
        return (
          <figure className="multiple" key={s.key}>
            <figcaption className="multiple-head">
              <span className="legend-line" style={{ background: s.color }} aria-hidden="true" />
              <span>{s.name}</span>
              <strong className="multiple-last">{formatInt(last)}</strong>
              <span className="muted">dernier pas</span>
            </figcaption>
            <div className="chart-box chart-box-sm">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data} syncId="debit" margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke={c.grid} />
                  <XAxis dataKey="t" tickFormatter={tick} stroke={c.axis} tick={{ fill: c.text2, fontSize: 11 }} tickLine={false} minTickGap={48} hide={i === 0} />
                  <YAxis tickFormatter={formatCompact} stroke={c.axis} tick={{ fill: c.text2, fontSize: 11 }} tickLine={false} axisLine={false} width={44} />
                  <Tooltip
                    cursor={{ stroke: c.axis, strokeWidth: 1 }}
                    content={<ChartTooltip formatLabel={(l) => formatDateTime(String(l))} formatValue={(v) => formatInt(v)} />}
                  />
                  <Area type="monotone" dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} fill={s.color} fillOpacity={0.1} isAnimationActive={false} activeDot={{ r: 4, stroke: c.surface, strokeWidth: 2 }} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </figure>
        );
      })}
    </div>
  );
}

function OutcomesDonut({ outcomes }: { outcomes: Overview["requests"]["outcomes_1h"] }) {
  const { theme } = useTheme();
  const c = theme.chart;
  const total = OUTCOMES.reduce((s, o) => s + outcomes[o.key], 0);
  const rows = OUTCOMES.map((o) => ({ ...o, value: outcomes[o.key], color: c.series[o.slot] }));
  return (
    <div className="donut-wrap">
      <div className="donut" role="img" aria-label={`Succès ${formatPct(outcomes.ok / Math.max(1, total))} des ${formatInt(total)} requêtes de la dernière heure`}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={rows} dataKey="value" nameKey="label" innerRadius="74%" outerRadius="100%" startAngle={90} endAngle={-270} stroke={c.surface} strokeWidth={2} cornerRadius={4} isAnimationActive={false}>
              {rows.map((r) => (
                <Cell key={r.key} fill={r.color} />
              ))}
            </Pie>
            <Tooltip content={<ChartTooltip formatValue={(v) => `${formatInt(v)} (${formatPct(v / Math.max(1, total))})`} />} />
          </PieChart>
        </ResponsiveContainer>
        <div className="donut-center" aria-hidden="true">
          <strong>{formatPct(outcomes.ok / Math.max(1, total))}</strong>
          <span>de succès</span>
        </div>
      </div>
      <table className="legend-table">
        <caption className="sr-only">Résultats des requêtes de la dernière heure</caption>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row">
                <span className="legend-dot" style={{ background: r.color }} aria-hidden="true" />
                {r.label}
              </th>
              <td>{formatInt(r.value)}</td>
              <td className="muted">{formatPct(r.value / Math.max(1, total))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
