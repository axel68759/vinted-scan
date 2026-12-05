import { useState } from "react";
import { ExternalLink as ExternalIcon } from "lucide-react";
import { api, type Deal } from "../api";
import { useApi } from "../hooks/useApi";
import { useNow } from "../hooks/useNow";
import { Card, Empty, LoadState, PageHeader } from "../components/ui";
import { Segmented } from "../components/Segmented";
import { CatalogSelect } from "../components/CatalogSelect";
import { ExternalLink, ItemPhoto } from "../components/ItemPhoto";
import { formatCents, formatGap, formatInt, formatRelative, shortPath } from "../lib/format";

const RATIOS = [
  { value: "0.4", label: "≤ 40 %" },
  { value: "0.5", label: "≤ 50 %" },
  { value: "0.6", label: "≤ 60 %" },
] as const;
type Ratio = (typeof RATIOS)[number]["value"];

export default function DealsPage() {
  const [ratio, setRatio] = useState<Ratio>("0.6");
  const [catalogId, setCatalogId] = useState<number | undefined>();
  const res = useApi(() => api.deals({ catalog_id: catalogId, max_ratio: Number(ratio), limit: 48 }), `deals-${catalogId ?? ""}-${ratio}`, 60_000);
  const now = useNow(30_000);
  return (
    <>
      <PageHeader title="Bonnes affaires" subtitle="Annonces des 7 derniers jours sous la médiane de leur groupe (catégorie × marque × état)." />
      <div className="filters">
        <Segmented label="Prix maximum par rapport à la médiane" options={RATIOS} value={ratio} onChange={setRatio} />
        <CatalogSelect value={catalogId} onChange={setCatalogId} />
      </div>
      {!res.data ? (
        <LoadState error={res.error} />
      ) : res.data.length === 0 ? (
        <Empty>Aucune annonce sous ce seuil pour le moment.</Empty>
      ) : (
        <div className="deals" data-dim={res.loading || undefined}>
          {res.data.map((d) => (
            <DealCard key={d.id} d={d} now={now} />
          ))}
        </div>
      )}
    </>
  );
}

function DealCard({ d, now }: { d: Deal; now: number }) {
  const barPct = Math.max(4, Math.min(100, d.ratio * 100));
  return (
    <Card className="deal card-flush">
      <ItemPhoto src={d.photo_url} alt={d.title} className="deal-photo" />
      <div className="deal-body">
        <div className="deal-top">
          <span className="deal-gap">{formatGap(d.ratio)}</span>
          <span className="muted">{formatRelative(d.first_seen_at, now)}</span>
        </div>
        <h2 className="deal-title">{d.title}</h2>
        <p className="deal-meta">
          {[d.brand, d.condition, d.size].filter(Boolean).join(" · ")}
        </p>
        <div className="deal-prices">
          <strong className="deal-price">{formatCents(d.price_cents)}</strong>
          <span className="muted">médiane {formatCents(d.median_cents, { round: true })}</span>
        </div>
        <div className="deal-bar" aria-hidden="true">
          <span className="deal-bar-fill" style={{ width: `${barPct}%` }} />
          <span className="deal-bar-median" />
        </div>
        <p className="deal-group muted" title={d.catalog_path ?? undefined}>
          {shortPath(d.catalog_path)} · groupe de {formatInt(d.group_n)}
        </p>
        <ExternalLink href={d.url} className="deal-link">
          Voir sur Vinted <ExternalIcon size={14} aria-hidden="true" />
        </ExternalLink>
      </div>
    </Card>
  );
}
