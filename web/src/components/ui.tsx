import type { ReactNode } from "react";
import { PlatformScope, PlatformSegmented } from "./Platform";
import { usePlatformUi } from "../platform/PlatformContext";
import { AlertTriangle, CheckCircle2, CircleAlert, CircleDashed, Info, XCircle } from "lucide-react";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  const ui = usePlatformUi();
  return (
    <header className="page-header" data-ui={ui}>
      <div className="page-head-main">
        <h1 className="page-title">
          <span className="page-crumb">
            vscan
            {ui === "b" && (
              <>
                <span className="page-crumb-sep" aria-hidden="true">
                  ·
                </span>
                <PlatformScope />
              </>
            )}
          </span>
          <span className="page-name">{title}</span>
        </h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {ui === "a" && (
        <div className="page-scope">
          <span className="page-scope-label" aria-hidden="true">
            Plateforme
          </span>
          <PlatformSegmented />
        </div>
      )}
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

export function Card({
  title,
  subtitle,
  actions,
  children,
  className = "",
  dim = false,
}: {
  title?: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Rechargement en cours : on garde le rendu précédent, atténué. */
  dim?: boolean;
}) {
  return (
    <section className={`card ${className}`} data-dim={dim || undefined}>
      {(title || actions) && (
        <div className="card-head">
          <div>
            {title && <h2 className="card-title">{title}</h2>}
            {subtitle && <p className="card-subtitle">{subtitle}</p>}
          </div>
          {actions && <div className="card-actions">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Kpi({ label, value, sub, icon, tone }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; tone?: Tone }) {
  return (
    <div className="kpi" data-tone={tone}>
      <div className="kpi-label">
        {icon}
        <span>{label}</span>
      </div>
      <div className="kpi-value">{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  );
}

export type Tone = "good" | "warn" | "crit" | "info" | "muted";

const TONE_ICON: Record<Tone, typeof Info> = {
  good: CheckCircle2,
  warn: AlertTriangle,
  crit: XCircle,
  info: Info,
  muted: CircleDashed,
};

/** État : toujours icône + libellé, jamais la couleur seule. */
export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  const Icon = TONE_ICON[tone];
  return (
    <span className="status" data-tone={tone}>
      <Icon size={14} aria-hidden="true" />
      {children}
    </span>
  );
}

export function LoadState({ error, label = "Chargement…" }: { error?: string | null; label?: string }) {
  if (error) {
    return (
      <div className="load-state" role="alert">
        <CircleAlert size={18} aria-hidden="true" />
        <span>Impossible de joindre l'API : {error}</span>
      </div>
    );
  }
  return (
    <div className="load-state" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

/** Jauge fine : piste du même ton, remplissage selon la gravité. */
export function Meter({ value, tone, label }: { value: number; tone: Tone; label: string }) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  return (
    <span className="meter" data-tone={tone} role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label={label}>
      <span className="meter-fill" style={{ width: `${pct}%` }} />
    </span>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}
