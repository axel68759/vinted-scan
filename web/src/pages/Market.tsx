import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Market } from "../api";
import { useApi } from "../hooks/useApi";
import { Card, Empty, LoadState, PageHeader } from "../components/ui";
import { Segmented } from "../components/Segmented";
import { RankedBars } from "../components/RankedBars";
import { CatalogSelect } from "../components/CatalogSelect";
import { ChartTooltip } from "../components/ChartTooltip";
import { useTheme } from "../theme/ThemeContext";
import { SERIES_ROLE } from "../theme/themes";
import { usePlatform, usePlatformCatalog } from "../platform/PlatformContext";
import { platformLabel } from "../platform/platforms";
import { formatCents, formatCompact, formatDay, formatInt } from "../lib/format";

const DAYS = [
  { value: "7", label: "7 j" },
  { value: "30", label: "30 j" },
  { value: "90", label: "90 j" },
] as const;

/** « Femmes > Vêtements > Robes » → « Robes », avec le parent en indice. */
export function shortPath(path: string): { label: string; parent: string } {
  const parts = path.split(" > ");
  return { label: parts[parts.length - 1] ?? path, parent: parts.slice(0, -1).join(" › ") };
}

export default function MarketPage() {
  const [days, setDays] = useState<string>("30");
  const [platform] = usePlatform();
  const [catalogId, setCatalogId] = usePlatformCatalog(platform);
  const res = useApi(() => api.market({ catalog_id: catalogId, days: Number(days), platform }), `market-${platform ?? ""}-${catalogId ?? ""}-${days}`);
  return (
    <>
      <PageHeader title="Marché" subtitle={platform ? "Volumes et prix médians des annonces vues sur la période." : "Volumes et prix médians des annonces vues sur la période ; les volumes additionnent les plateformes, chaque catégorie reste dans la sienne."} />
      <div className="filters">
        <Segmented label="Période" options={DAYS} value={days as (typeof DAYS)[number]["value"]} onChange={setDays} />
        <CatalogSelect value={catalogId} onChange={setCatalogId} platform={platform} />
      </div>
      {!res.data ? (
        <LoadState error={res.error} />
      ) : res.data.top_catalogs.length === 0 && res.data.top_brands.length === 0 ? (
        <Empty>{platform ? `Aucune annonce ${platformLabel(platform)} sur la période pour le moment.` : "Aucune annonce sur la période pour le moment."}</Empty>
      ) : (
        <MarketBody m={res.data} dim={res.loading} showPlatform={!platform} />
      )}
    </>
  );
}

function MarketBody({ m, dim, showPlatform }: { m: Market; dim: boolean; showPlatform: boolean }) {
  const { theme } = useTheme();
  const c = theme.chart;
  const priceColor = c.series[SERIES_ROLE.prices];
  const newColor = c.series[SERIES_ROLE.itemsNew];
  const hist = m.price_histogram.map((b) => ({
    ...b,
    label: b.to_cents >= 100000 ? `${formatCents(b.from_cents, { round: true })} et +` : `${b.from_cents / 100}–${formatCents(b.to_cents, { round: true })}`,
  }));
  const axis = { stroke: c.axis, tick: { fill: c.text2, fontSize: 11 }, tickLine: false } as const;
  return (
    <div className="stack">
      <div className="grid-2">
        <Card title="Catégories les plus actives" subtitle="Volume d'annonces et prix médian" dim={dim}>
          <RankedBars
            caption="Catégories les plus actives"
            color={priceColor}
            rows={m.top_catalogs.map((t) => {
              const s = shortPath(t.path);
              // Vue Tous : la plateforme suit le nom (« Vêtements · Leboncoin »), les ids se recoupent.
              const label = showPlatform && t.platform ? `${s.label} · ${platformLabel(t.platform)}` : s.label;
              return { key: `${t.platform ?? ""}-${t.catalog_id}`, label, hint: t.path, n: t.n, median_cents: t.median_cents };
            })}
          />
        </Card>
        <Card title="Marques les plus actives" subtitle="Volume d'annonces et prix médian" dim={dim}>
          <RankedBars caption="Marques les plus actives" color={priceColor} rows={m.top_brands.map((b) => ({ key: b.brand, label: b.brand, n: b.n, median_cents: b.median_cents }))} />
        </Card>
      </div>
      <div className="grid-2">
        <Card title="Répartition des prix" subtitle="Nombre d'annonces par tranche de prix" dim={dim}>
          <div className="chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={hist} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
                <CartesianGrid vertical={false} stroke={c.grid} />
                <XAxis dataKey="label" {...axis} interval={0} angle={-30} textAnchor="end" height={52} />
                <YAxis tickFormatter={formatCompact} {...axis} axisLine={false} width={44} />
                <Tooltip cursor={{ fill: c.grid, opacity: 0.5 }} content={<ChartTooltip formatValue={(v) => `${formatInt(v)} annonces`} />} />
                <Bar dataKey="n" name="Annonces" fill={priceColor} radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Nouvelles annonces par jour" subtitle="Volume quotidien" dim={dim}>
          <div className="chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={m.daily} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke={c.grid} />
                <XAxis dataKey="day" tickFormatter={formatDay} {...axis} minTickGap={24} />
                <YAxis tickFormatter={formatCompact} {...axis} axisLine={false} width={44} />
                <Tooltip
                  cursor={{ fill: c.grid, opacity: 0.5 }}
                  content={<ChartTooltip formatLabel={(l) => formatDay(String(l))} formatValue={(v) => `${formatInt(v)} annonces`} />}
                />
                <Bar dataKey="new_items" name="Nouvelles annonces" fill={newColor} radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
      <Card title="Par état" subtitle="Volume et prix médian selon l'état déclaré" dim={dim}>
        <RankedBars caption="Annonces par état" color={priceColor} rows={m.conditions.map((x) => ({ key: x.condition, label: x.condition, n: x.n, median_cents: x.median_cents }))} />
      </Card>
    </div>
  );
}
