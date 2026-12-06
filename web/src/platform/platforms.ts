import type { Platform } from "../api/types";

export interface PlatformDef {
  id: Platform;
  /** Nom affiché (badges, liens). */
  label: string;
  /** Rang dans la palette catégorielle du thème : cyan pour Vinted, orange pour leboncoin
   * (proches des couleurs des deux marques, et déjà validés par le skill dataviz). */
  slot: 0 | 2;
}

export const PLATFORMS: readonly PlatformDef[] = [
  { id: "vinted", label: "Vinted", slot: 0 },
  { id: "leboncoin", label: "Leboncoin", slot: 2 },
];

export const PLATFORM_IDS: Platform[] = PLATFORMS.map((p) => p.id);

export function platformDef(id: string | null | undefined): PlatformDef | undefined {
  return PLATFORMS.find((p) => p.id === id);
}

export function isPlatform(v: string | null | undefined): v is Platform {
  return platformDef(v) !== undefined;
}

/** Nom affichable d'une plateforme, même inconnue (une nouvelle source côté API). */
export function platformLabel(id: string | null | undefined): string {
  return platformDef(id)?.label ?? (id ? id : "—");
}

/** Présentation de la plateforme dans l'interface (prototypes, `?ui=a|b`). */
export type PlatformUi = "a" | "b";
export const PLATFORM_UI_IDS: PlatformUi[] = ["a", "b"];
export const DEFAULT_PLATFORM_UI: PlatformUi = "a";

/** `?ui=` l'emporte, puis le choix retenu, puis le défaut. */
export function resolvePlatformUi(search: string, stored: string | null): PlatformUi {
  const fromUrl = new URLSearchParams(search).get("ui");
  if (fromUrl && (PLATFORM_UI_IDS as string[]).includes(fromUrl)) return fromUrl as PlatformUi;
  if (stored && (PLATFORM_UI_IDS as string[]).includes(stored)) return stored as PlatformUi;
  return DEFAULT_PLATFORM_UI;
}
