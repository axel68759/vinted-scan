import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Heart, Search } from "lucide-react";
import { api, type ItemsQuery, type ItemsSort } from "../api";
import { useApi } from "../hooks/useApi";
import { useNow } from "../hooks/useNow";
import { Card, Empty, LoadState, PageHeader } from "../components/ui";
import { CatalogSelect } from "../components/CatalogSelect";
import { ExternalLink, ItemPhoto } from "../components/ItemPhoto";
import { formatCents, formatInt, formatRelative } from "../lib/format";

const PAGE = 50;
const SORTS: { value: ItemsSort; label: string }[] = [
  { value: "recent", label: "Plus récentes" },
  { value: "price_asc", label: "Prix croissant" },
  { value: "price_desc", label: "Prix décroissant" },
  { value: "favourites", label: "Plus de favoris" },
];

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Saisie en euros (« 12,50 ») → centimes ; `undefined` si vide ou invalide. */
export function eurosToCents(raw: string): number | undefined {
  const s = raw.trim().replace(",", ".");
  if (!s) return undefined;
  const n = Number(s);
  if (!Number.isFinite(n) || n < 0) return undefined;
  return Math.round(n * 100);
}

export default function ItemsPage() {
  const [q, setQ] = useState("");
  const [brand, setBrand] = useState("");
  const [catalogId, setCatalogId] = useState<number | undefined>();
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [sort, setSort] = useState<ItemsSort>("recent");
  const [page, setPage] = useState(0);
  const now = useNow(30_000);

  const qDeb = useDebounced(q.trim(), 250);
  const brandDeb = useDebounced(brand.trim(), 250);
  const minDeb = useDebounced(minPrice, 300);
  const maxDeb = useDebounced(maxPrice, 300);
  const query: ItemsQuery = {
    q: qDeb || undefined,
    brand: brandDeb || undefined,
    catalog_id: catalogId,
    min_price: eurosToCents(minDeb),
    max_price: eurosToCents(maxDeb),
    sort,
    limit: PAGE,
    offset: page * PAGE,
  };
  const key = JSON.stringify(query);
  const res = useApi(() => api.items(query), key);
  const brands = useApi(() => api.market({ days: 30 }).then((m) => m.top_brands.map((b) => b.brand)), "brands");

  // Tout changement de filtre ramène à la première page.
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(0);
  };

  const total = res.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  return (
    <>
      <PageHeader title="Annonces" subtitle="Toutes les annonces collectées, avec recherche et filtres." />
      <form className="filters" role="search" onSubmit={(e) => e.preventDefault()}>
        <label className="field field-grow">
          <span className="field-label">Recherche</span>
          <span className="input-icon">
            <Search size={16} aria-hidden="true" />
            <input type="search" placeholder="Titre ou marque" value={q} onChange={(e) => reset(setQ)(e.target.value)} />
          </span>
        </label>
        <CatalogSelect value={catalogId} onChange={reset(setCatalogId)} />
        <label className="field">
          <span className="field-label">Marque</span>
          <input list="brands" placeholder="Toutes" value={brand} onChange={(e) => reset(setBrand)(e.target.value)} />
          <datalist id="brands">
            {(brands.data ?? []).map((b) => (
              <option key={b} value={b} />
            ))}
          </datalist>
        </label>
        <label className="field field-price">
          <span className="field-label">Prix min (€)</span>
          <input inputMode="decimal" placeholder="0" value={minPrice} onChange={(e) => reset(setMinPrice)(e.target.value)} />
        </label>
        <label className="field field-price">
          <span className="field-label">Prix max (€)</span>
          <input inputMode="decimal" placeholder="∞" value={maxPrice} onChange={(e) => reset(setMaxPrice)(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">Tri</span>
          <select value={sort} onChange={(e) => reset(setSort)(e.target.value as ItemsSort)}>
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      </form>
      {!res.data ? (
        <LoadState error={res.error} />
      ) : (
        <Card className="card-flush" dim={res.loading}>
          {res.data.items.length === 0 ? (
            <Empty>Aucune annonce ne correspond à ces filtres.</Empty>
          ) : (
            <div className="table-wrap">
              <table className="table table-items">
                <thead>
                  <tr>
                    <th scope="col">
                      <span className="sr-only">Photo</span>
                    </th>
                    <th scope="col">Annonce</th>
                    <th scope="col">Catégorie</th>
                    <th scope="col">Taille</th>
                    <th scope="col">État</th>
                    <th scope="col" className="num">
                      Prix
                    </th>
                    <th scope="col" className="num">
                      Total
                    </th>
                    <th scope="col" className="num">
                      <Heart size={14} aria-label="Favoris" />
                    </th>
                    <th scope="col">Vue</th>
                  </tr>
                </thead>
                <tbody>
                  {res.data.items.map((it) => (
                    <tr key={it.id}>
                      <td>
                        <ItemPhoto src={it.photo_url} alt="" className="thumb" />
                      </td>
                      <td>
                        <ExternalLink href={it.url} className="item-title">
                          {it.title}
                        </ExternalLink>
                        <span className="muted item-brand">{it.brand}</span>
                      </td>
                      <td className="muted" title={it.catalog_path}>
                        {it.catalog_path.split(" > ").slice(-2).join(" › ")}
                      </td>
                      <td>{it.size}</td>
                      <td>{it.condition}</td>
                      <td className="num strong">{formatCents(it.price_cents)}</td>
                      <td className="num muted">{formatCents(it.total_price_cents)}</td>
                      <td className="num">{formatInt(it.favourite_count)}</td>
                      <td className="muted">{formatRelative(it.first_seen_at, now)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <nav className="pager" aria-label="Pagination">
            <span className="muted">
              {formatInt(total)} annonces · page {formatInt(page + 1)} sur {formatInt(pages)}
            </span>
            <div className="toolbar">
              <button type="button" className="btn" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                <ChevronLeft size={16} aria-hidden="true" />
                Précédente
              </button>
              <button type="button" className="btn" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>
                Suivante
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            </div>
          </nav>
        </Card>
      )}
    </>
  );
}
