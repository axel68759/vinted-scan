// Formes exactes de docs/api.md. Montants en centimes, dates ISO 8601 UTC.

export interface Overview {
  scraper: {
    state: string;
    healthy: boolean;
    version: string;
    started_at: string;
    last_beat_at: string;
  };
  items: { total: number; last_hour: number; last_24h: number; with_catalog: number };
  requests: {
    per_min: number;
    last_hour: number;
    error_rate_1h: number;
    outcomes_1h: Outcomes;
  };
  proxies: { total: number; healthy: number };
  coverage: { leaves: number; polled_24h: number; overdue: number };
  backfill: { pending: number; done: number; split: number };
}

export interface Outcomes {
  ok: number;
  http_429: number;
  http_403: number;
  http_other: number;
  net_errors: number;
}

export type MetricsWindow = "1h" | "24h" | "7d";

export interface MetricBucket extends Outcomes {
  t: string;
  requests: number;
  items_new: number;
  items_updated: number;
  latency_ms_avg: number;
}

export type LogLevel = "debug" | "info" | "warning" | "error" | "critical";

export interface LogEvent {
  id: number;
  ts: string;
  level: LogLevel;
  component: string;
  event: string;
  data: Record<string, unknown>;
}

export interface EventsQuery {
  limit?: number;
  level?: LogLevel;
  component?: string;
  before_id?: number;
}

export interface ProxyHealth {
  proxy: string;
  healthy: boolean;
  score: number;
  interval_s: number;
  cooldown_until: string | null;
  consecutive_failures: number;
  last_status: string;
  last_used_at: string | null;
  requests_total: number;
  ok_total: number;
  requests_1h: number;
  success_rate_1h: number;
  latency_ms_avg_1h: number;
}

export interface CoverageCatalog {
  catalog_id: number;
  path: string;
  last_run_at: string | null;
  next_run_at: string | null;
  interval_s: number;
  last_new: number;
  items: number;
  backfill: { pending: number; done: number };
}

export interface Coverage {
  summary: { leaves: number; polled_24h: number; overdue: number; never: number };
  catalogs: CoverageCatalog[];
}

export interface CoverageQuery {
  sort?: string;
  limit?: number;
  offset?: number;
}

export interface Market {
  top_catalogs: { catalog_id: number; path: string; n: number; median_cents: number }[];
  top_brands: { brand: string; n: number; median_cents: number }[];
  conditions: { condition: string; n: number; median_cents: number }[];
  price_histogram: { from_cents: number; to_cents: number; n: number }[];
  daily: { day: string; new_items: number; median_cents: number }[];
}

export interface MarketQuery {
  catalog_id?: number;
  days?: number;
}

export interface Deal {
  id: number;
  title: string;
  price_cents: number;
  median_cents: number;
  ratio: number;
  group_n: number;
  brand: string;
  condition: string;
  size: string | null;
  catalog_id: number;
  catalog_path: string | null;
  url: string;
  photo_url: string | null;
  first_seen_at: string;
}

export interface DealsQuery {
  catalog_id?: number;
  brand?: string;
  max_ratio?: number;
  limit?: number;
}

export type ItemsSort = "recent" | "price_asc" | "price_desc" | "favourites";

export interface Item {
  id: number;
  title: string;
  price_cents: number;
  total_price_cents: number | null;
  brand: string | null;
  size: string | null;
  condition: string | null;
  catalog_id: number | null;
  catalog_path: string | null;
  url: string;
  photo_url: string | null;
  favourite_count: number;
  first_seen_at: string;
  last_seen_at: string;
}

export interface ItemsPage {
  total: number;
  items: Item[];
}

export interface ItemsQuery {
  q?: string;
  catalog_id?: number;
  brand?: string;
  min_price?: number;
  max_price?: number;
  sort?: ItemsSort;
  limit?: number;
  offset?: number;
}

export interface CatalogNode {
  id: number;
  parent_id: number | null;
  title: string;
  path: string;
  depth: number;
  is_leaf: boolean;
}

/** Ce que les pages consomment : le client réel et le mock l'implémentent tous deux. */
export interface Api {
  overview(): Promise<Overview>;
  metrics(window: MetricsWindow, bucket: number): Promise<MetricBucket[]>;
  events(q?: EventsQuery): Promise<LogEvent[]>;
  proxies(): Promise<ProxyHealth[]>;
  coverage(q?: CoverageQuery): Promise<Coverage>;
  market(q?: MarketQuery): Promise<Market>;
  deals(q?: DealsQuery): Promise<Deal[]>;
  items(q?: ItemsQuery): Promise<ItemsPage>;
  catalogs(): Promise<CatalogNode[]>;
  /** Abonnement au flux live ; rend une fonction de désabonnement. */
  /**
   * Flux live. `lastId` : plus grand id déjà reçu (historique) ; le serveur rejoue la suite.
   * Reconnexion automatique, qui reprend après le dernier id vu.
   */
  stream(
    onEvent: (e: LogEvent) => void,
    onStatus?: (s: StreamStatus) => void,
    lastId?: number,
  ): () => void;
}

export type StreamStatus = "connecting" | "open" | "error";
