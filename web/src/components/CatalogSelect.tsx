import { useId, useMemo } from "react";
import { api, type CatalogNode, type Platform } from "../api";
import { useApi } from "../hooks/useApi";

const cache = new Map<Platform, Promise<CatalogNode[]>>();
function loadCatalogs(platform: Platform): Promise<CatalogNode[]> {
  let p = cache.get(platform);
  if (!p) {
    p = api.catalogs(platform).catch((e: unknown) => {
      cache.delete(platform);
      throw e;
    });
    cache.set(platform, p);
  }
  return p;
}

const NO_CATALOGS: Promise<CatalogNode[]> = Promise.resolve([]);

export const CATALOG_NEEDS_PLATFORM = "Une catégorie appartient à une seule plateforme : choisissez Vinted ou Leboncoin pour filtrer par catégorie.";

/**
 * Filtre par catégorie feuille de la plateforme choisie, groupées par univers (Femmes, Mode…).
 * En vue Tous, désactivé : un id de catégorie n'existe que dans sa plateforme (l'API répond 422).
 */
export function CatalogSelect({ value, onChange, platform, label = "Catégorie" }: { value: number | undefined; onChange: (id: number | undefined) => void; platform: Platform | undefined; label?: string }) {
  const hintId = useId();
  const res = useApi(() => (platform ? loadCatalogs(platform) : NO_CATALOGS), `catalogs-${platform ?? ""}`);
  const groups = useMemo(() => {
    const m = new Map<string, CatalogNode[]>();
    if (!platform) return [];
    for (const c of res.data ?? []) {
      if (!c.is_leaf || c.platform !== platform) continue;
      const root = c.path.split(" > ")[0];
      const arr = m.get(root) ?? [];
      arr.push(c);
      m.set(root, arr);
    }
    return [...m];
  }, [res.data, platform]);
  const disabled = !platform;
  return (
    <label className="field" title={disabled ? CATALOG_NEEDS_PLATFORM : undefined}>
      <span className="field-label">{label}</span>
      <select value={disabled ? "" : (value ?? "")} disabled={disabled} aria-describedby={disabled ? hintId : undefined} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : undefined)}>
        <option value="">{disabled ? "Choisir une plateforme" : "Toutes"}</option>
        {groups.map(([root, leaves]) => (
          <optgroup key={root} label={root}>
            {leaves.map((c) => (
              <option key={c.id} value={c.id}>
                {c.path.split(" > ").slice(1).join(" › ")}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      {disabled && (
        <span className="sr-only" id={hintId}>
          {CATALOG_NEEDS_PLATFORM}
        </span>
      )}
    </label>
  );
}
