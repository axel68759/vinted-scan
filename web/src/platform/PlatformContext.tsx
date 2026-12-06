import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type { Platform } from "../api/types";
import { DEFAULT_PLATFORM_UI, isPlatform, resolvePlatformUi, type PlatformUi } from "./platforms";

/** Paramètre d'URL de la plateforme choisie : `?p=vinted|leboncoin`, absent = Tous. */
export const PLATFORM_PARAM = "p";

/**
 * Plateforme choisie dans le sélecteur global, lue et écrite dans l'URL : elle survit au
 * rechargement, au partage du lien et à la navigation (les liens de la barre latérale la
 * reportent). `undefined` = toutes les plateformes.
 */
export function usePlatform(): [Platform | undefined, (p: Platform | undefined) => void] {
  const [params, setParams] = useSearchParams();
  const raw = params.get(PLATFORM_PARAM);
  const platform = isPlatform(raw) ? raw : undefined;
  const setPlatform = useCallback(
    (p: Platform | undefined) =>
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        if (p) next.set(PLATFORM_PARAM, p);
        else next.delete(PLATFORM_PARAM);
        return next;
      }),
    [setParams],
  );
  return [platform, setPlatform];
}

/**
 * Filtre catégorie lié à une plateforme : un id de catégorie n'a de sens que dans sa
 * plateforme. Changer de plateforme l'efface donc (sans effet de bord : la valeur est
 * simplement ignorée quand la plateforme ne correspond plus). En vue Tous, pas de catégorie.
 */
export function usePlatformCatalog(platform: Platform | undefined): [number | undefined, (id: number | undefined) => void] {
  const [sel, setSel] = useState<{ platform: Platform; id: number } | null>(null);
  const catalogId = platform && sel?.platform === platform ? sel.id : undefined;
  const setCatalogId = useCallback((id: number | undefined) => setSel(platform && id !== undefined ? { platform, id } : null), [platform]);
  return [catalogId, setCatalogId];
}

// --- Variante de présentation (prototypes `?ui=a|b`) ------------------------------------------

const KEY = "vscan.platformUi";

function readStored(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

const UiCtx = createContext<PlatformUi>(DEFAULT_PLATFORM_UI);

export function PlatformUiProvider({ children, initial }: { children: ReactNode; initial?: PlatformUi }) {
  const [ui] = useState<PlatformUi>(() => initial ?? resolvePlatformUi(window.location.search, readStored()));
  useEffect(() => {
    document.documentElement.dataset.platformUi = ui;
    try {
      localStorage.setItem(KEY, ui);
    } catch {
      // stockage indisponible : la variante vaut pour la page seulement
    }
  }, [ui]);
  return <UiCtx.Provider value={ui}>{children}</UiCtx.Provider>;
}

export const usePlatformUi = () => useContext(UiCtx);
