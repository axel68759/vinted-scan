import { httpApi } from "./client";
import { mockApi } from "./mock";
import type { Api } from "./types";

export type * from "./types";

const MOCK_KEY = "vscan.mock";

/**
 * Mode mock : `VITE_MOCK=1` au build/dev, ou `?mock=1` dans l'URL (retenu pour la session,
 * `?mock=0` l'annule). Le branchement sur la vraie API ne touche donc aucun composant.
 */
export function isMock(search: string = typeof window !== "undefined" ? window.location.search : ""): boolean {
  if (import.meta.env.VITE_MOCK === "1") return true;
  const flag = new URLSearchParams(search).get("mock");
  try {
    if (flag === "1") sessionStorage.setItem(MOCK_KEY, "1");
    if (flag === "0") sessionStorage.removeItem(MOCK_KEY);
    return sessionStorage.getItem(MOCK_KEY) === "1";
  } catch {
    return flag === "1";
  }
}

export const api: Api = isMock() ? mockApi : httpApi;
