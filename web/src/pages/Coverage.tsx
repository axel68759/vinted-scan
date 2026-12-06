import { useState } from "react";
import { api, type CoverageCatalog } from "../api";
import { useApi } from "../hooks/useApi";
import { useNow } from "../hooks/useNow";
import { Card, Empty, Kpi, LoadState, PageHeader, Status } from "../components/ui";
import { Segmented } from "../components/Segmented";
import { PlatformBadge } from "../components/Platform";
import { usePlatform } from "../platform/PlatformContext";
import { platformLabel } from "../platform/platforms";
import { formatDuration, formatInt, formatPct, formatRelative } from "../lib/format";

type View = "all" | "late";

/** Retard en secondes (> 0 si le prochain passage est dépassé), `null` si jamais passé. */
export function lateness(c: CoverageCatalog, now: number): number | null {
  if (!c.next_run_at) return null;
  return (now - Date.parse(c.next_run_at)) / 1000;
}

export default function CoveragePage() {
  const [platform] = usePlatform();
  const res = useApi(() => api.coverage({ sort: "overdue", limit: 100, platform }), `coverage-${platform ?? ""}`, 15_000);
  const now = useNow(1000);
  const [view, setView] = useState<View>("all");
  const cov = res.data;
  return (
    <>
      <PageHeader
        title="Couverture"
        subtitle="Passage du planificateur sur chaque catégorie feuille ; les retards en premier."
        actions={
          <Segmented
            label="Catégories affichées"
            options={[
              { value: "all", label: "Toutes" },
              { value: "late", label: "En retard" },
            ]}
            value={view}
            onChange={setView}
          />
        }
      />
      {!cov ? (
        <LoadState error={res.error} />
      ) : (
        <div className="stack">
          <div className="kpi-row kpi-row-4">
            <Kpi label="Catégories feuilles" value={formatInt(cov.summary.leaves)} />
            <Kpi label="Passées sur 24 h" value={formatPct(cov.summary.polled_24h / Math.max(1, cov.summary.leaves), 0)} sub={`${formatInt(cov.summary.polled_24h)} catégories`} />
            <Kpi label="En retard" value={formatInt(cov.summary.overdue)} tone={cov.summary.overdue ? "warn" : "good"} sub={<Status tone={cov.summary.overdue ? "warn" : "good"}>{cov.summary.overdue ? "À surveiller" : "À l'heure"}</Status>} />
            <Kpi label="Jamais passées" value={formatInt(cov.summary.never)} tone={cov.summary.never ? "warn" : "good"} />
          </div>
          <Card className="card-flush" title="Catégories" subtitle={`${formatInt(cov.catalogs.length)} premières, triées par retard`}>
            {cov.catalogs.length === 0 ? (
              <Empty>{platform ? `Aucune catégorie ${platformLabel(platform)} suivie pour le moment.` : "Aucune catégorie suivie pour le moment."}</Empty>
            ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    {!platform && <th scope="col">Plateforme</th>}
                    <th scope="col">Catégorie</th>
                    <th scope="col">État</th>
                    <th scope="col">Dernier passage</th>
                    <th scope="col">Prochain passage</th>
                    <th scope="col" className="num">Intervalle</th>
                    <th scope="col" className="num">Nouvelles</th>
                    <th scope="col" className="num">Annonces</th>
                    <th scope="col" className="num">Rattrapage</th>
                  </tr>
                </thead>
                <tbody>
                  {cov.catalogs
                    .filter((c) => view === "all" || (lateness(c, now) ?? 1) > 0)
                    .map((c) => {
                      const late = lateness(c, now);
                      const isLate = late === null || late > 0;
                      return (
                        <tr key={`${c.platform}-${c.catalog_id}`} data-late={isLate || undefined}>
                          {!platform && (
                            <td>
                              <PlatformBadge platform={c.platform} />
                            </td>
                          )}
                          <td>
                            <span className="path">{c.path}</span>
                            <span className="muted mono"> #{c.catalog_id}</span>
                          </td>
                          <td>
                            {late === null ? (
                              <Status tone="crit">Jamais passée</Status>
                            ) : late > 0 ? (
                              <Status tone="warn">Retard {formatDuration(late)}</Status>
                            ) : (
                              <Status tone="good">À l'heure</Status>
                            )}
                          </td>
                          <td className="muted">{formatRelative(c.last_run_at, now)}</td>
                          <td>{c.next_run_at ? formatRelative(c.next_run_at, now) : "—"}</td>
                          <td className="num">{formatDuration(c.interval_s)}</td>
                          <td className="num">{formatInt(c.last_new)}</td>
                          <td className="num">{formatInt(c.items)}</td>
                          <td className="num">
                            {formatInt(c.backfill.done)} / {formatInt(c.backfill.done + c.backfill.pending)}
                          </td>
                        </tr>
                      );
                    })}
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
