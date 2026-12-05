import { useMemo } from "react";
import { api, type CatalogNode } from "../api";
import { useApi } from "../hooks/useApi";

let cache: Promise<CatalogNode[]> | null = null;
const loadCatalogs = () => (cache ??= api.catalogs().catch((e: unknown) => {
  cache = null;
  throw e;
}));

/** Filtre par catégorie feuille, groupées par univers (Femmes, Hommes…). */
export function CatalogSelect({ value, onChange, label = "Catégorie" }: { value: number | undefined; onChange: (id: number | undefined) => void; label?: string }) {
  const res = useApi(loadCatalogs, "catalogs");
  const groups = useMemo(() => {
    const m = new Map<string, CatalogNode[]>();
    for (const c of res.data ?? []) {
      if (!c.is_leaf) continue;
      const root = c.path.split(" > ")[0];
      const arr = m.get(root) ?? [];
      arr.push(c);
      m.set(root, arr);
    }
    return [...m];
  }, [res.data]);
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : undefined)}>
        <option value="">Toutes</option>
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
    </label>
  );
}
