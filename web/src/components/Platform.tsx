import { Layers } from "lucide-react";
import type { CSSProperties } from "react";
import type { Platform } from "../api/types";
import { usePlatform, usePlatformUi } from "../platform/PlatformContext";
import { PLATFORMS, platformDef, platformLabel } from "../platform/platforms";
import { useTheme } from "../theme/ThemeContext";

/** Couleur d'une plateforme dans le thème courant (palette catégorielle validée). */
export function usePlatformColor(): (id: string | null | undefined) => string {
  const { theme } = useTheme();
  return (id) => {
    const def = platformDef(id);
    return def ? theme.chart.series[def.slot] : theme.chart.text2;
  };
}

/**
 * Badge plateforme d'une ligne : toujours le nom en texte (jamais la couleur seule).
 * Variante A : pastille teintée ; variante B : point de couleur + nom.
 */
export function PlatformBadge({ platform }: { platform: string | null | undefined }) {
  const ui = usePlatformUi();
  const color = usePlatformColor()(platform);
  return (
    <span className="platform-badge" data-ui={ui} data-platform={platform ?? undefined} style={{ "--plat": color } as CSSProperties}>
      {ui === "b" && <span className="platform-dot" aria-hidden="true" />}
      {platformLabel(platform)}
    </span>
  );
}

const OPTIONS: { value: Platform | undefined; label: string }[] = [{ value: undefined, label: "Tous" }, ...PLATFORMS.map((p) => ({ value: p.id, label: p.label }))];

/** Variante A : contrôle segmenté dans l'en-tête de page, au-dessus du titre. */
export function PlatformSegmented() {
  const [platform, setPlatform] = usePlatform();
  return (
    <div className="segmented platform-switch" data-ui="a" role="group" aria-label="Plateforme">
      {OPTIONS.map((o) => (
        <button key={o.label} type="button" aria-pressed={o.value === platform} onClick={() => setPlatform(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Variante B : liste verticale dans la barre latérale, un point de couleur par plateforme. */
export function PlatformRail() {
  const [platform, setPlatform] = usePlatform();
  const color = usePlatformColor();
  return (
    <div className="platform-rail" data-ui="b" role="group" aria-label="Plateforme">
      <span className="platform-rail-title" aria-hidden="true">
        Source
      </span>
      {OPTIONS.map((o) => (
        <button
          key={o.label}
          type="button"
          className="platform-rail-btn"
          aria-pressed={o.value === platform}
          onClick={() => setPlatform(o.value)}
          style={{ "--plat": o.value ? color(o.value) : undefined } as CSSProperties}
        >
          {o.value ? <span className="platform-dot" aria-hidden="true" /> : <Layers size={13} aria-hidden="true" />}
          <span>{o.label}</span>
        </button>
      ))}
    </div>
  );
}

/** Rappel de la plateforme courante dans le fil d'Ariane (variante B : le sélecteur est loin). */
export function PlatformScope() {
  const [platform] = usePlatform();
  const color = usePlatformColor()(platform);
  return (
    <span className="platform-scope" style={{ "--plat": color } as CSSProperties}>
      {platform ? <span className="platform-dot" aria-hidden="true" /> : null}
      {platform ? platformLabel(platform) : "Toutes plateformes"}
    </span>
  );
}
