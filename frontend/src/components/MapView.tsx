import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import maplibregl, { GeoJSONSource, Map as MLMap } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { baseStyle } from "../lib/mapStyle";
import { DrawController, DrawKind } from "../lib/draw";
import type { Analysis, DrawnShape } from "../lib/api";

export interface MapHandle {
  finish: () => void;
  cancel: () => void;
  undo: () => void;
}

interface Props {
  center: [number, number];
  parcels: GeoJSON.FeatureCollection | null;
  contextLayers: Record<string, GeoJSON.FeatureCollection>;
  layerVisibility: Record<string, boolean>;
  selectedId: string | null;
  analysis: Analysis | null;
  drawnShapes: DrawnShape[];
  drawMode: "idle" | DrawKind;
  onParcelClick: (id: string) => void;
  onShapeCommit: (polygon: GeoJSON.Feature<GeoJSON.Polygon>, kind: DrawKind) => void;
  onAreaChange: (acres: number, kind: "idle" | DrawKind) => void;
}

const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function bounds(f: GeoJSON.Feature): maplibregl.LngLatBounds {
  const b = new maplibregl.LngLatBounds();
  const walk = (c: any) => (typeof c[0] === "number" ? b.extend(c as [number, number]) : c.forEach(walk));
  walk((f.geometry as any).coordinates);
  return b;
}

const MapView = forwardRef<MapHandle, Props>((props, ref) => {
  const elRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const drawRef = useRef<DrawController | null>(null);
  const readyRef = useRef(false);
  const fittedRef = useRef(false);
  const [mapReady, setMapReady] = useState(false);
  const modeRef = useRef(props.drawMode);
  const cbRef = useRef(props);
  cbRef.current = props;
  modeRef.current = props.drawMode;

  useImperativeHandle(ref, () => ({
    finish: () => drawRef.current?.finish(),
    cancel: () => drawRef.current?.cancel(),
    undo: () => drawRef.current?.undoVertex(),
  }));

  // Create the map once.
  useEffect(() => {
    if (!elRef.current) return;
    const map = new maplibregl.Map({
      container: elRef.current,
      style: baseStyle,
      center: props.center,
      zoom: 14,
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "bottom-left");

    // Keep the WebGL canvas matched to the (flex) container size. Without this
    // the map can stay stuck at MapLibre's default 400x300 if it was created
    // before the container finished laying out.
    const ro = new ResizeObserver(() => map.resize());
    ro.observe(elRef.current);

    map.on("load", () => {
      const src = (id: string) => map.addSource(id, { type: "geojson", data: EMPTY });
      ["parcels", "ctx-flood", "ctx-wetlands", "ctx-buildings", "excluded", "buildable", "drawn"].forEach(src);

      // Parcels (faint fill for click target + outline + selected highlight).
      map.addLayer({ id: "parcels-fill", type: "fill", source: "parcels",
        paint: { "fill-color": "#000", "fill-opacity": 0.01 } });
      map.addLayer({ id: "parcels-line", type: "line", source: "parcels",
        paint: { "line-color": "#5b6473", "line-width": 0.6, "line-opacity": 0.7 } });

      // Context constraint layers across the whole AOI (for orientation).
      map.addLayer({ id: "ctx-flood", type: "fill", source: "ctx-flood",
        paint: { "fill-color": "#3aa0ff", "fill-opacity": 0.12, "fill-outline-color": "#3aa0ff" } });
      map.addLayer({ id: "ctx-wetlands", type: "fill", source: "ctx-wetlands",
        paint: { "fill-color": "#1fb6a6", "fill-opacity": 0.18, "fill-outline-color": "#1fb6a6" } });
      map.addLayer({ id: "ctx-buildings", type: "fill", source: "ctx-buildings",
        paint: { "fill-color": "#8a8f98", "fill-opacity": 0.35, "fill-outline-color": "#6b7178" } });

      // Selected parcel highlight.
      map.addLayer({ id: "parcels-selected", type: "line", source: "parcels",
        filter: ["==", ["get", "id"], "___none___"],
        paint: { "line-color": "#f4c542", "line-width": 2.5 } });

      // Analysis output: excluded (by category color) + buildable (green).
      map.addLayer({ id: "excluded-fill", type: "fill", source: "excluded",
        paint: { "fill-color": ["get", "color"], "fill-opacity": 0.55 } });
      map.addLayer({ id: "excluded-line", type: "line", source: "excluded",
        paint: { "line-color": ["get", "color"], "line-width": 0.8 } });
      map.addLayer({ id: "buildable-fill", type: "fill", source: "buildable",
        paint: { "fill-color": "#37b24d", "fill-opacity": 0.5 } });
      map.addLayer({ id: "buildable-line", type: "line", source: "buildable",
        paint: { "line-color": "#2b8a3e", "line-width": 1.5 } });

      // Committed carve-outs (red) / restores (green).
      map.addLayer({ id: "drawn-fill", type: "fill", source: "drawn",
        paint: { "fill-color": ["get", "color"], "fill-opacity": 0.12 } });
      map.addLayer({ id: "drawn-line", type: "line", source: "drawn",
        paint: { "line-color": ["get", "color"], "line-width": 2 } });

      drawRef.current = new DrawController(map, {
        onCommit: (poly, kind) => cbRef.current.onShapeCommit(poly, kind),
        onAreaChange: (acres, kind) => cbRef.current.onAreaChange(acres, kind),
      });

      map.on("click", "parcels-fill", (e) => {
        if (modeRef.current !== "idle") return;
        const id = e.features?.[0]?.properties?.id;
        if (id != null) cbRef.current.onParcelClick(String(id));
      });
      map.on("mouseenter", "parcels-fill", () => {
        if (modeRef.current === "idle") map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "parcels-fill", () => {
        if (modeRef.current === "idle") map.getCanvas().style.cursor = "";
      });

      readyRef.current = true;
      syncAll();
      setMapReady(true);
    });

    return () => { ro.disconnect(); drawRef.current?.destroy(); map.remove(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const setData = (id: string, data: GeoJSON.FeatureCollection | GeoJSON.Feature | null) => {
    const s = mapRef.current?.getSource(id) as GeoJSONSource | undefined;
    if (s) s.setData((data as any) ?? EMPTY);
  };

  const syncAll = () => {
    const p = cbRef.current;
    setData("parcels", p.parcels);
    setData("ctx-flood", p.contextLayers.flood ?? EMPTY);
    setData("ctx-wetlands", p.contextLayers.wetlands ?? EMPTY);
    setData("ctx-buildings", p.contextLayers.buildings ?? EMPTY);
    setData("excluded", p.analysis?.excluded ?? EMPTY);
    setData("buildable", p.analysis ? { type: "FeatureCollection", features: [p.analysis.buildable] } : EMPTY);
    setData("drawn", {
      type: "FeatureCollection",
      features: p.drawnShapes.map((s) => ({
        ...s.polygon,
        properties: { color: s.kind === "carve" ? "#e0556e" : "#2ea36b" },
      })),
    });
  };

  // Push data updates.
  useEffect(() => { if (readyRef.current) setData("parcels", props.parcels); }, [props.parcels, mapReady]);
  useEffect(() => {
    if (!readyRef.current) return;
    setData("ctx-flood", props.contextLayers.flood ?? EMPTY);
    setData("ctx-wetlands", props.contextLayers.wetlands ?? EMPTY);
    setData("ctx-buildings", props.contextLayers.buildings ?? EMPTY);
  }, [props.contextLayers, mapReady]);
  useEffect(() => {
    if (!readyRef.current) return;
    setData("excluded", props.analysis?.excluded ?? EMPTY);
    setData("buildable", props.analysis ? { type: "FeatureCollection", features: [props.analysis.buildable] } : EMPTY);
  }, [props.analysis, mapReady]);
  useEffect(() => { if (readyRef.current) syncAll(); }, [props.drawnShapes, mapReady]);

  // Selected parcel highlight + one-time fit to the default parcel.
  useEffect(() => {
    const map = mapRef.current;
    if (!readyRef.current || !map) return;
    map.setFilter("parcels-selected", ["==", ["get", "id"], props.selectedId ?? "___none___"]);
    if (!fittedRef.current && props.selectedId && props.parcels) {
      const f = props.parcels.features.find((x) => String(x.properties?.id) === props.selectedId);
      if (f) { map.fitBounds(bounds(f), { padding: 80, maxZoom: 17, duration: 800 }); fittedRef.current = true; }
    }
  }, [props.selectedId, props.parcels, mapReady]);

  // Layer visibility toggles.
  useEffect(() => {
    const map = mapRef.current;
    if (!readyRef.current || !map) return;
    const vis = (id: string, on: boolean) =>
      map.getLayer(id) && map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    vis("ctx-flood", props.layerVisibility.flood);
    vis("ctx-wetlands", props.layerVisibility.wetlands);
    vis("ctx-buildings", props.layerVisibility.buildings);
    vis("parcels-line", props.layerVisibility.parcels);
  }, [props.layerVisibility]);

  // Sync draw mode.
  useEffect(() => { drawRef.current?.setMode(props.drawMode); }, [props.drawMode]);

  return <div ref={elRef} style={{ position: "absolute", inset: 0 }} />;
});

MapView.displayName = "MapView";
export default MapView;
