import { memo, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from "react";
import { ArrowDownToLine, Eraser, Pause, Play } from "lucide-react";
import { api, type LogEvent, type LogLevel, type Platform, type StreamStatus } from "../api";
import { PlatformBadge } from "../components/Platform";
import { usePlatform } from "../platform/PlatformContext";
import { Card, PageHeader, Status, type Tone } from "../components/ui";
import { Segmented } from "../components/Segmented";
import { initialLiveState, liveReducer, matchesFilter, type LiveFilter } from "../lib/liveReducer";
import { eventFields } from "../lib/eventFields";
import { formatInt, formatTimeMs } from "../lib/format";

const LEVEL_OPTIONS: { value: LogLevel; label: string }[] = [
  { value: "debug", label: "Tout" },
  { value: "info", label: "Info +" },
  { value: "warning", label: "Alertes +" },
  { value: "error", label: "Erreurs" },
];

const LEVEL_LABEL: Record<LogLevel, string> = { debug: "DEBUG", info: "INFO", warning: "ALERTE", error: "ERREUR", critical: "CRITIQUE" };

const STATUS_TEXT: Record<StreamStatus, [Tone, string]> = {
  connecting: ["warn", "Connexion…"],
  open: ["good", "En direct"],
  error: ["crit", "Flux coupé"],
};

const FLUSH_MS = 100;

const Row = memo(function Row({ e, showPlatform }: { e: LogEvent; showPlatform: boolean }) {
  const fields = eventFields(e.data);
  return (
    <div className="log-row" data-level={e.level}>
      <time className="log-time" dateTime={e.ts}>
        {formatTimeMs(e.ts)}
      </time>
      <span className="log-level">{LEVEL_LABEL[e.level] ?? e.level}</span>
      {showPlatform && (
        <span className="log-plat">
          <PlatformBadge platform={e.platform ?? "vinted"} />
        </span>
      )}
      <span className="log-comp">{e.component}</span>
      <span className="log-event">{e.event}</span>
      <span className="log-fields">
        {fields.map((f) => (
          <span className="log-field" key={f.key} data-tone={f.tone}>
            <span className="log-field-k">{f.label}</span>
            <span className="log-field-v">{f.value}</span>
          </span>
        ))}
      </span>
    </div>
  );
});

/** Le flux SSE n'est pas filtré côté serveur : on garde ici les lignes de la plateforme choisie. */
const ofPlatform = (e: LogEvent, platform: Platform | undefined) => !platform || (e.platform ?? "vinted") === platform;

export default function LivePage() {
  const [platform] = usePlatform();
  // Changer de plateforme repart d'un journal vide (historique filtré par l'API, puis flux).
  return <LiveView key={platform ?? "all"} platform={platform} />;
}

function LiveView({ platform }: { platform: Platform | undefined }) {
  const [state, dispatch] = useReducer(liveReducer, undefined, () => initialLiveState());
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const [minLevel, setMinLevel] = useState<LogLevel>("debug");
  const [components, setComponents] = useState<ReadonlySet<string>>(new Set());
  const [text, setText] = useState("");
  const [autoScroll, setAutoScroll] = useState(true);
  const listRef = useRef<HTMLDivElement>(null);

  // Historique puis flux ; les événements sont regroupés par lots de 100 ms pour ne pas
  // re-rendre la liste à chaque ligne quand le débit monte.
  useEffect(() => {
    let alive = true;
    let batch: LogEvent[] = [];
    let off: (() => void) | null = null;
    // Le flux s'ouvre après l'historique, à partir de son plus grand id : pas de trou entre les deux.
    const startStream = (lastId?: number) => {
      if (!alive) return;
      off = api.stream(
        (e) => {
          if (ofPlatform(e, platform)) batch.push(e);
        },
        (s) => alive && setStatus(s),
        lastId,
        platform,
      );
    };
    let historyRetry: ReturnType<typeof setTimeout> | null = null;
    // Historique indisponible (API qui redémarre) : le flux part tout de suite, et l'historique
    // est redemandé avec backoff ; le réducteur fusionne les lignes plus anciennes à leur place.
    const loadHistory = (attempt: number) => {
      api.events({ limit: 500, platform }).then(
        (events) => {
          if (!alive) return;
          dispatch({ type: "seed", events });
          // Historique vide : le flux part du direct (un id 0 ferait rejouer toute la table).
          if (!off) startStream(events.length ? Math.max(...events.map((e) => e.id)) : undefined);
        },
        () => {
          if (!alive) return;
          if (!off) startStream();
          historyRetry = setTimeout(() => loadHistory(attempt + 1), Math.min(30_000, 2000 * 2 ** attempt));
        },
      );
    };
    loadHistory(0);
    const flush = setInterval(() => {
      if (!batch.length) return;
      const events = batch;
      batch = [];
      dispatch({ type: "receive", events });
    }, FLUSH_MS);
    return () => {
      alive = false;
      off?.();
      if (historyRetry) clearTimeout(historyRetry);
      clearInterval(flush);
    };
  }, [platform]);

  const allComponents = useMemo(() => {
    const s = new Set<string>(["client", "scheduler", "feed", "backfill", "catalogs", "stats", "scraper"]);
    for (const l of state.lines) s.add(l.component);
    return [...s].sort();
  }, [state.lines]);

  const filter: LiveFilter = useMemo(() => ({ minLevel, components, text: text.trim() }), [minLevel, components, text]);
  const visible = useMemo(() => state.lines.filter((l) => matchesFilter(l, filter)), [state.lines, filter]);

  useLayoutEffect(() => {
    const el = listRef.current;
    if (autoScroll && el) el.scrollTop = el.scrollHeight;
  }, [visible, autoScroll]);

  const onScroll = () => {
    const el = listRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    if (!atBottom && autoScroll) setAutoScroll(false);
    if (atBottom && !autoScroll) setAutoScroll(true);
  };

  const toggleComponent = (c: string) =>
    setComponents((prev) => {
      const next = new Set(prev);
      if (next.has(c)) next.delete(c);
      else next.add(c);
      return next;
    });

  const [tone, label] = STATUS_TEXT[status];
  return (
    <>
      <PageHeader
        title="Live"
        subtitle={
          <>
            <Status tone={state.paused ? "muted" : tone}>{state.paused ? "En pause" : label}</Status> Journal du scraper en direct (flux SSE).
          </>
        }
        actions={
          <div className="toolbar">
            <button type="button" className="btn" onClick={() => dispatch({ type: state.paused ? "resume" : "pause" })} aria-pressed={state.paused}>
              {state.paused ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />}
              {state.paused ? `Reprendre${state.pending.length ? ` (${formatInt(state.pending.length)})` : ""}` : "Pause"}
            </button>
            <button type="button" className="btn" aria-pressed={autoScroll} onClick={() => setAutoScroll((v) => !v)}>
              <ArrowDownToLine size={16} aria-hidden="true" />
              Défilement auto
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => dispatch({ type: "clear" })}>
              <Eraser size={16} aria-hidden="true" />
              Effacer
            </button>
          </div>
        }
      />
      <div className="filters">
        <Segmented label="Niveau minimum" options={LEVEL_OPTIONS} value={minLevel} onChange={setMinLevel} />
        <div className="chips" role="group" aria-label="Composants">
          {allComponents.map((c) => (
            <button key={c} type="button" className="chip" aria-pressed={components.has(c)} onClick={() => toggleComponent(c)}>
              {c}
            </button>
          ))}
        </div>
        <label className="field">
          <span className="sr-only">Chercher dans le journal</span>
          <input type="search" placeholder="Chercher (événement, proxy, statut…)" value={text} onChange={(ev) => setText(ev.target.value)} />
        </label>
      </div>
      <Card className="card-flush live-card">
        <div className="log" data-platforms={platform ? undefined : "all"} ref={listRef} onScroll={onScroll} role="log" aria-label="Journal en direct" aria-live="off" tabIndex={0}>
          {visible.map((e) => (
            <Row key={e.id} e={e} showPlatform={!platform} />
          ))}
          {!visible.length && <p className="empty">{state.lines.length ? "Aucune ligne ne correspond aux filtres." : "Aucune ligne pour le moment : le journal se remplit dès que le scraper écrit."}</p>}
        </div>
        <div className="log-foot">
          <span>
            {formatInt(visible.length)} affichées sur {formatInt(state.lines.length)} en mémoire (max {formatInt(state.max)})
          </span>
          {state.dropped > 0 && <span className="muted">{formatInt(state.dropped)} plus anciennes écartées</span>}
        </div>
      </Card>
    </>
  );
}
