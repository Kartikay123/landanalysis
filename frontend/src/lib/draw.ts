import type { Map as MLMap, MapMouseEvent, GeoJSONSource } from "maplibre-gl";
import { planarAreaAcres } from "./area";

export type DrawKind = "carve" | "restore";
type Mode = "idle" | DrawKind;

const COLORS: Record<DrawKind, string> = { carve: "#e0556e", restore: "#2ea36b" };

interface Opts {
  onCommit: (polygon: GeoJSON.Feature<GeoJSON.Polygon>, kind: DrawKind) => void;
  onAreaChange: (acres: number, kind: Mode) => void;
}

/**
 * A minimal, dependency-free polygon draw tool for MapLibre.
 * Click to add vertices; double-click / Finish / Enter to commit; Esc to cancel.
 */
export class DrawController {
  private map: MLMap;
  private opts: Opts;
  private mode: Mode = "idle";
  private points: [number, number][] = [];
  private cursor: [number, number] | null = null;

  constructor(map: MLMap, opts: Opts) {
    this.map = map;
    this.opts = opts;
    map.addSource("draw-preview", { type: "geojson", data: this.empty() });
    map.addLayer({
      id: "draw-fill", type: "fill", source: "draw-preview",
      filter: ["==", "$type", "Polygon"],
      paint: { "fill-color": ["get", "color"], "fill-opacity": 0.25 },
    });
    map.addLayer({
      id: "draw-line", type: "line", source: "draw-preview",
      filter: ["==", "$type", "LineString"],
      paint: { "line-color": ["get", "color"], "line-width": 2, "line-dasharray": [2, 1] },
    });
    map.addLayer({
      id: "draw-vertex", type: "circle", source: "draw-preview",
      filter: ["==", "$type", "Point"],
      paint: {
        "circle-radius": 4, "circle-color": "#fff",
        "circle-stroke-color": ["get", "color"], "circle-stroke-width": 2,
      },
    });

    map.on("click", this.onClick);
    map.on("mousemove", this.onMove);
    map.on("dblclick", this.onDblClick);
    window.addEventListener("keydown", this.onKey);
  }

  setMode(mode: Mode) {
    this.points = [];
    this.cursor = null;
    this.mode = mode;
    this.map.getCanvas().style.cursor = mode === "idle" ? "" : "crosshair";
    if (mode === "idle") this.map.doubleClickZoom.enable();
    else this.map.doubleClickZoom.disable();
    this.render();
  }

  getMode(): Mode {
    return this.mode;
  }

  finish() {
    if (this.mode === "idle" || this.points.length < 3) {
      this.setMode("idle");
      return;
    }
    const ring = [...this.points, this.points[0]];
    const feature: GeoJSON.Feature<GeoJSON.Polygon> = {
      type: "Feature",
      properties: {},
      geometry: { type: "Polygon", coordinates: [ring] },
    };
    this.opts.onCommit(feature, this.mode as DrawKind);
    this.setMode("idle");
  }

  cancel() {
    this.setMode("idle");
  }

  undoVertex() {
    if (this.mode !== "idle" && this.points.length) {
      this.points.pop();
      this.render();
    }
  }

  private onClick = (e: MapMouseEvent) => {
    if (this.mode === "idle") return;
    e.preventDefault();
    this.points.push([e.lngLat.lng, e.lngLat.lat]);
    this.render();
  };

  private onMove = (e: MapMouseEvent) => {
    if (this.mode === "idle" || !this.points.length) return;
    this.cursor = [e.lngLat.lng, e.lngLat.lat];
    this.render();
  };

  private onDblClick = (e: MapMouseEvent) => {
    if (this.mode === "idle") return;
    e.preventDefault();
    // The dblclick also fires a click; drop the duplicate vertex before finishing.
    if (this.points.length > 1) this.points.pop();
    this.finish();
  };

  private onKey = (e: KeyboardEvent) => {
    if (this.mode === "idle") return;
    if (e.key === "Enter") this.finish();
    else if (e.key === "Escape") this.cancel();
    else if (e.key === "Backspace") this.undoVertex();
  };

  private empty(): GeoJSON.FeatureCollection {
    return { type: "FeatureCollection", features: [] };
  }

  private render() {
    const color = this.mode === "idle" ? "#888" : COLORS[this.mode];
    const feats: GeoJSON.Feature[] = [];
    const live = this.cursor ? [...this.points, this.cursor] : this.points;

    if (this.points.length >= 3) {
      feats.push({
        type: "Feature", properties: { color },
        geometry: { type: "Polygon", coordinates: [[...live, live[0]]] },
      });
    }
    if (live.length >= 2) {
      feats.push({
        type: "Feature", properties: { color },
        geometry: { type: "LineString", coordinates: live },
      });
    }
    for (const p of this.points) {
      feats.push({ type: "Feature", properties: { color }, geometry: { type: "Point", coordinates: p } });
    }
    (this.map.getSource("draw-preview") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection", features: feats,
    });

    const acres = this.points.length >= 3 ? planarAreaAcres(this.points) : 0;
    this.opts.onAreaChange(acres, this.mode);
  }

  destroy() {
    this.map.off("click", this.onClick);
    this.map.off("mousemove", this.onMove);
    this.map.off("dblclick", this.onDblClick);
    window.removeEventListener("keydown", this.onKey);
  }
}
