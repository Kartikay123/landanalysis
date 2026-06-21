// Typed wrappers around the backend API.

export interface Meta {
  aoi_bbox: [number, number, number, number];
  center: [number, number];
  counts: Record<string, number>;
  sources: Record<string, { name: string; url: string }>;
  fetched_at: string;
  default_parcel_id: string;
  setbacks: Record<string, { buffer_m: number; label: string; source: string }>;
  priority: string[];
  options: Record<string, boolean>;
  category_colors: Record<string, string>;
}

export interface BreakdownItem {
  category: string;
  label: string;
  acres: number;
  pct: number;
  buffer_m: number;
  source: string;
  color: string;
}

export interface Totals {
  parcel_acres: number;
  buildable_acres: number;
  buildable_acres_exact: number;
  excluded_acres: number;
  restored_acres: number;
  buildable_pct: number;
}

export interface Analysis {
  parcel_id: string;
  totals: Totals;
  breakdown: BreakdownItem[];
  buildable: GeoJSON.Feature;
  excluded: GeoJSON.FeatureCollection;
  meta: {
    crs: string;
    area_method: string;
    latitude_deg: number;
    mercator_area_inflation: number;
    buildable_acres_equal_area: number;
    buffer_distance_scale: number;
    sum_check_acres: number;
  };
}

export interface DrawnShape {
  id: string;
  kind: "carve" | "restore";
  polygon: GeoJSON.Feature<GeoJSON.Polygon>;
}

async function getJSON<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} -> ${r.status}`);
  return r.json();
}

export const getMeta = () => getJSON<Meta>("/api/meta");
export const getParcels = () => getJSON<GeoJSON.FeatureCollection>("/api/parcels");
export const getLayer = (name: string) =>
  getJSON<GeoJSON.FeatureCollection>(`/api/layers/${name}`);

export interface AnalyzeArgs {
  parcelId: string;
  setbacks?: Record<string, number>;
  options?: Record<string, boolean>;
  carveouts?: GeoJSON.Feature[];
  restores?: GeoJSON.Feature[];
}

export async function analyze(args: AnalyzeArgs): Promise<Analysis> {
  const r = await fetch("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      parcel_id: args.parcelId,
      setbacks: args.setbacks,
      options: args.options,
      carveouts: args.carveouts,
      restores: args.restores,
    }),
  });
  if (!r.ok) throw new Error(`analyze -> ${r.status}`);
  return r.json();
}
