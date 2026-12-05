import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { THEMES, THEME_IDS, type ThemeDef, type ThemeId } from "./themes";

const KEY = "vscan.theme";

/** `?theme=a|b|c` l'emporte, puis le choix retenu, puis A. */
export function resolveTheme(search: string, stored: string | null): ThemeId {
  const fromUrl = new URLSearchParams(search).get("theme");
  if (fromUrl && (THEME_IDS as string[]).includes(fromUrl)) return fromUrl as ThemeId;
  if (stored && (THEME_IDS as string[]).includes(stored)) return stored as ThemeId;
  return "a";
}

function readStored(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

interface ThemeCtx {
  theme: ThemeDef;
  setTheme: (id: ThemeId) => void;
}

const Ctx = createContext<ThemeCtx>({ theme: THEMES.a, setTheme: () => {} });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState<ThemeId>(() => resolveTheme(window.location.search, readStored()));

  useEffect(() => {
    document.documentElement.dataset.theme = id;
    try {
      localStorage.setItem(KEY, id);
    } catch {
      // stockage indisponible : le thème vaut pour la page seulement
    }
  }, [id]);

  const setTheme = useCallback((next: ThemeId) => setId(next), []);
  const value = useMemo(() => ({ theme: THEMES[id], setTheme }), [id, setTheme]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useTheme = () => useContext(Ctx);
