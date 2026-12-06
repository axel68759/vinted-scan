import { api, type ProxyHealth } from "../api";
import { useApi } from "../hooks/useApi";
import { useNow } from "../hooks/useNow";
import { Card, Empty, Kpi, LoadState, Meter, PageHeader, Status, type Tone } from "../components/ui";
import { PlatformBadge } from "../components/Platform";
import { usePlatform } from "../platform/PlatformContext";
import { platformLabel } from "../platform/platforms";
import { formatDecimal, formatDuration, formatInt, formatPct, formatRelative } from "../lib/format";

function scoreTone(score: number): Tone {
  if (score >= 0.8) return "good";
  if (score >= 0.5) return "warn";
  return "crit";
}

const LAST_STATUS: Record<string, string> = { ok: "OK", http_429: "429", http_403: "403", http_other: "HTTP", net_error: "Réseau", net_errors: "Réseau" };

function Cooldown({ until, now }: { until: string | null; now: number }) {
  if (!until) return <span className="muted">—</span>;
  const left = (Date.parse(until) - now) / 1000;
  if (left <= 0) return <span className="muted">terminé</span>;
  return (
    <Status tone="warn">
      <span className="num">{formatDuration(left)}</span>
    </Status>
  );
}

export default function ProxiesPage() {
  const [platform] = usePlatform();
  const res = useApi(() => api.proxies(platform), `proxies-${platform ?? ""}`, 5_000);
  const now = useNow(1000);
  const list = res.data;
  return (
    <>
      <PageHeader title="Proxies" subtitle="Santé de chaque sortie ; les identifiants sont masqués (jamais d'URL de proxy)." />
      {!list ? (
        <LoadState error={res.error} />
      ) : (
        <div className="stack">
          <div className="kpi-row kpi-row-4">
            <Kpi label="Sains" value={`${list.filter((p) => p.healthy).length} / ${list.length}`} />
            <Kpi label="En repos" value={formatInt(list.filter((p) => p.cooldown_until && Date.parse(p.cooldown_until) > now).length)} />
            <Kpi label="Requêtes sur 1 h" value={formatInt(list.reduce((s, p) => s + p.requests_1h, 0))} />
            <Kpi label="Succès moyen sur 1 h" value={formatPct(weightedSuccess(list))} />
          </div>
          <Card className="card-flush" title="Santé par proxy" subtitle={platform ? "Triés du moins bon au meilleur score" : "Triés du moins bon au meilleur score ; chaque plateforme a ses propres sorties"}>
            {list.length === 0 ? (
              <Empty>{platform ? `Aucun proxy ${platformLabel(platform)} en service pour le moment.` : "Aucun proxy en service pour le moment."}</Empty>
            ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    {!platform && <th scope="col">Plateforme</th>}
                    <th scope="col">Proxy</th>
                    <th scope="col">État</th>
                    <th scope="col">Score</th>
                    <th scope="col" className="num">Intervalle</th>
                    <th scope="col">Repos restant</th>
                    <th scope="col" className="num">Succès 1 h</th>
                    <th scope="col" className="num">Requêtes 1 h</th>
                    <th scope="col" className="num">Latence moy.</th>
                    <th scope="col">Dernier statut</th>
                    <th scope="col">Dernier usage</th>
                  </tr>
                </thead>
                <tbody>
                  {[...list]
                    .sort((a, b) => a.score - b.score)
                    .map((p) => (
                      <tr key={`${p.platform}-${p.proxy}`}>
                        {!platform && (
                          <td>
                            <PlatformBadge platform={p.platform} />
                          </td>
                        )}
                        <td className="mono">{p.proxy}</td>
                        <td>
                          <Status tone={p.healthy ? "good" : "crit"}>{p.healthy ? "Sain" : "Écarté"}</Status>
                        </td>
                        <td>
                          <span className="score">
                            <Meter value={p.score} tone={scoreTone(p.score)} label={`Score ${formatPct(p.score, 0)}`} />
                            <span className="num">{formatDecimal(p.score * 100)}</span>
                          </span>
                        </td>
                        <td className="num">{formatDecimal(p.interval_s)} s</td>
                        <td>
                          <Cooldown until={p.cooldown_until} now={now} />
                        </td>
                        <td className="num">{formatPct(p.success_rate_1h)}</td>
                        <td className="num">{formatInt(p.requests_1h)}</td>
                        <td className="num">{formatInt(p.latency_ms_avg_1h)} ms</td>
                        <td>
                          <Status tone={p.last_status === "ok" ? "good" : "warn"}>{LAST_STATUS[p.last_status] ?? p.last_status}</Status>
                          {p.consecutive_failures > 0 && <span className="muted"> · {p.consecutive_failures} échec{p.consecutive_failures > 1 ? "s" : ""}</span>}
                        </td>
                        <td className="muted">{formatRelative(p.last_used_at, now)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

function weightedSuccess(list: ProxyHealth[]): number {
  const total = list.reduce((s, p) => s + p.requests_1h, 0);
  if (!total) return 0;
  return list.reduce((s, p) => s + p.success_rate_1h * p.requests_1h, 0) / total;
}
