import { useEffect, useMemo, useRef, useState } from "react";
import MapView, { MapHandle } from "./components/MapView";
import Sidebar from "./components/Sidebar";
import {
  analyze, getLayer, getMeta, getParcels,
  Analysis, DrawnShape, Meta,
} from "./lib/api";
import type { DrawKind } from "./lib/draw";

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [parcels, setParcels] = useState<GeoJSON.FeatureCollection | null>(null);
  const [contextLayers, setContextLayers] = useState<Record<string, GeoJSON.FeatureCollection>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(false);

  const [setbacks, setSetbacks] = useState<Record<string, number>>({});
  const [options, setOptions] = useState<Record<string, boolean>>({});
  const [drawMode, setDrawMode] = useState<"idle" | DrawKind>("idle");
  const [drawingArea, setDrawingArea] = useState(0);
  const [drawnShapes, setDrawnShapes] = useState<DrawnShape[]>([]);
  const [layerVisibility, setLayerVisibility] = useState<Record<string, boolean>>({
    flood: true, wetlands: true, buildings: true, parcels: true,
  });

  const mapRef = useRef<MapHandle>(null);
  const timer = useRef<number>();

  // Initial load.
  useEffect(() => {
    (async () => {
      const [m, p, flood, wetlands, buildings] = await Promise.all([
        getMeta(), getParcels(),
        getLayer("flood"), getLayer("wetlands"), getLayer("buildings"),
      ]);
      setMeta(m);
      setParcels(p);
      setContextLayers({ flood, wetlands, buildings });
      setSetbacks(Object.fromEntries(Object.entries(m.setbacks).map(([k, v]) => [k, v.buffer_m])));
      setOptions(m.options);
      setSelectedId(m.default_parcel_id);
    })().catch((e) => console.error(e));
  }, []);

  const carveouts = useMemo(
    () => drawnShapes.filter((s) => s.kind === "carve").map((s) => s.polygon),
    [drawnShapes]
  );
  const restores = useMemo(
    () => drawnShapes.filter((s) => s.kind === "restore").map((s) => s.polygon),
    [drawnShapes]
  );

  // Debounced re-analysis on any input change.
  useEffect(() => {
    if (!selectedId) return;
    setLoading(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(async () => {
      try {
        setAnalysis(await analyze({ parcelId: selectedId, setbacks, options, carveouts, restores }));
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
    }, 160);
    return () => window.clearTimeout(timer.current);
  }, [selectedId, setbacks, options, carveouts, restores]);

  const selectedLabel = useMemo(() => {
    if (!selectedId || !parcels) return null;
    const f = parcels.features.find((x) => String(x.properties?.id) === selectedId);
    return (f?.properties?.label as string) ?? `Parcel ${selectedId}`;
  }, [selectedId, parcels]);

  const onParcelClick = (id: string) => {
    if (id !== selectedId) {
      setSelectedId(id);
      setDrawnShapes([]); // carve/restore are parcel-specific
    }
  };

  const onShapeCommit = (polygon: GeoJSON.Feature<GeoJSON.Polygon>, kind: DrawKind) => {
    setDrawnShapes((s) => [...s, { id: crypto.randomUUID(), kind, polygon }]);
    setDrawMode("idle");
    setDrawingArea(0);
  };

  return (
    <div className="app">
      <Sidebar
        meta={meta}
        analysis={analysis}
        loading={loading}
        selectedLabel={selectedLabel}
        setbacks={setbacks}
        options={options}
        onSetback={(k, v) => setSetbacks((s) => ({ ...s, [k]: v }))}
        onOption={(k, v) => setOptions((o) => ({ ...o, [k]: v }))}
        onResetSetbacks={() => {
          if (meta) {
            setSetbacks(Object.fromEntries(Object.entries(meta.setbacks).map(([k, v]) => [k, v.buffer_m])));
            setOptions(meta.options);
          }
        }}
        drawMode={drawMode}
        drawingArea={drawingArea}
        onSetDrawMode={(m) => { setDrawMode(m); setDrawingArea(0); }}
        onFinish={() => mapRef.current?.finish()}
        onUndo={() => mapRef.current?.undo()}
        onCancel={() => { mapRef.current?.cancel(); setDrawMode("idle"); }}
        drawnShapes={drawnShapes}
        onDeleteShape={(id) => setDrawnShapes((s) => s.filter((x) => x.id !== id))}
        onClearDrawn={() => setDrawnShapes([])}
        layerVisibility={layerVisibility}
        onToggleLayer={(k, v) => setLayerVisibility((l) => ({ ...l, [k]: v }))}
      />
      <div className="map-wrap">
        {meta && (
          <MapView
            ref={mapRef}
            center={meta.center}
            parcels={parcels}
            contextLayers={contextLayers}
            layerVisibility={layerVisibility}
            selectedId={selectedId}
            analysis={analysis}
            drawnShapes={drawnShapes}
            drawMode={drawMode}
            onParcelClick={onParcelClick}
            onShapeCommit={onShapeCommit}
            onAreaChange={(acres) => setDrawingArea(acres)}
          />
        )}
      </div>
    </div>
  );
}
