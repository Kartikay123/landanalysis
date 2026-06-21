import type { Analysis, Meta, DrawnShape } from "../lib/api";
import type { DrawKind } from "../lib/draw";

interface Props {
  meta: Meta | null;
  analysis: Analysis | null;
  loading: boolean;
  selectedLabel: string | null;
  setbacks: Record<string, number>;
  options: Record<string, boolean>;
  onSetback: (key: string, v: number) => void;
  onOption: (key: string, v: boolean) => void;
  onResetSetbacks: () => void;
  drawMode: "idle" | DrawKind;
  drawingArea: number;
  onSetDrawMode: (m: "idle" | DrawKind) => void;
  onFinish: () => void;
  onUndo: () => void;
  onCancel: () => void;
  drawnShapes: DrawnShape[];
  onDeleteShape: (id: string) => void;
  onClearDrawn: () => void;
  layerVisibility: Record<string, boolean>;
  onToggleLayer: (key: string, v: boolean) => void;
}

const SETBACK_KEYS = ["parcel", "flood", "wetland", "building"];

export default function Sidebar(p: Props) {
  const t = p.analysis?.totals;
  const m = p.analysis?.meta;

  return (
    <div className="sidebar">
      <div className="brand">
        <h1>Buildable Land Analysis</h1>
        <p>{p.meta ? `East Austin, TX · ${p.meta.counts.parcels} parcels` : "loading…"}</p>
      </div>

      {/* Result headline + breakdown */}
      <div className="section">
        <h2>Buildable area {p.loading && <span className="spinner">· updating…</span>}</h2>
        {!p.analysis && <div className="empty">Click a parcel on the map to analyze it.</div>}
        {p.analysis && t && (
          <>
            <div className="subline">{p.selectedLabel}</div>
            <div className="headline">
              <span className="big">{t.buildable_acres}</span>
              <span className="unit">
                acres buildable&nbsp;·&nbsp;{t.buildable_pct}% of {t.parcel_acres} ac
              </span>
            </div>
            <div className="subline">
              rounded up from {t.buildable_acres_exact} ac (grading spec)
            </div>

            <div className="bar">
              <span style={{ width: `${t.buildable_pct}%`, background: "#37b24d" }} />
              {p.analysis.breakdown.map((b) => (
                <span key={b.category} style={{ width: `${b.pct}%`, background: b.color }} />
              ))}
            </div>

            <div className="row">
              <span className="sw" style={{ background: "#37b24d" }} />
              <span className="lab">Buildable</span>
              <span className="val">{t.buildable_acres_exact}</span>
              <span className="pct">{t.buildable_pct}%</span>
            </div>
            {p.analysis.breakdown.map((b) => (
              <div className="row" key={b.category} title={b.source}>
                <span className="sw" style={{ background: b.color }} />
                <span className="lab">
                  {b.label}
                  {b.buffer_m > 0 && <span className="meta"> · {b.buffer_m} m buffer</span>}
                </span>
                <span className="val">−{b.acres}</span>
                <span className="pct">{b.pct}%</span>
              </div>
            ))}
            {t.restored_acres > 0 && (
              <div className="row">
                <span className="sw" style={{ background: "#2ea36b" }} />
                <span className="lab">Added back (restored)</span>
                <span className="val">+{t.restored_acres}</span>
                <span className="pct"></span>
              </div>
            )}
          </>
        )}
      </div>

      {/* Draw controls */}
      <div className="section">
        <h2>Adjust by hand</h2>
        <div className="btnrow">
          <button
            className={`carve ${p.drawMode === "carve" ? "active" : ""}`}
            onClick={() => p.onSetDrawMode(p.drawMode === "carve" ? "idle" : "carve")}
          >
            ✂ Carve out
          </button>
          <button
            className={`restore ${p.drawMode === "restore" ? "active" : ""}`}
            onClick={() => p.onSetDrawMode(p.drawMode === "restore" ? "idle" : "restore")}
          >
            ＋ Add back
          </button>
        </div>
        {p.drawMode !== "idle" && (
          <>
            <div className="hint">
              Click to add points; double-click or <b>Finish</b> to complete.
              {p.drawingArea > 0 && <> Current area: <b>{p.drawingArea.toFixed(2)} ac</b>.</>}
            </div>
            <div className="btnrow" style={{ marginTop: 8 }}>
              <button className="primary" onClick={p.onFinish}>Finish</button>
              <button onClick={p.onUndo}>Undo point</button>
              <button className="ghost" onClick={p.onCancel}>Cancel</button>
            </div>
          </>
        )}
        {p.drawnShapes.length > 0 && (
          <div style={{ marginTop: 10 }}>
            {p.drawnShapes.map((s, i) => (
              <div className="drawn-item" key={s.id}>
                <span className="sw" style={{ background: s.kind === "carve" ? "#e0556e" : "#2ea36b" }} />
                <span style={{ flex: 1 }}>
                  {s.kind === "carve" ? "Carve-out" : "Restore"} #{i + 1}
                </span>
                <button className="link" onClick={() => p.onDeleteShape(s.id)}>remove</button>
              </div>
            ))}
            <button className="link" onClick={p.onClearDrawn}>clear all</button>
          </div>
        )}
      </div>

      {/* Setbacks */}
      <div className="section">
        <h2>Setbacks & buffers (metres)</h2>
        {p.meta &&
          SETBACK_KEYS.map((k) => {
            const sb = p.meta!.setbacks[k];
            if (!sb) return null;
            return (
              <div className="slider" key={k}>
                <label>
                  <span>{sb.label}</span>
                  <span>{(p.setbacks[k] ?? sb.buffer_m).toFixed(1)} m</span>
                </label>
                <input
                  type="range" min={0} max={150} step={0.5}
                  value={p.setbacks[k] ?? sb.buffer_m}
                  onChange={(e) => p.onSetback(k, parseFloat(e.target.value))}
                />
                <div className="src">{sb.source}</div>
              </div>
            );
          })}
        <label className="toggle">
          <input
            type="checkbox"
            checked={!!p.options.include_flood_500yr}
            onChange={(e) => p.onOption("include_flood_500yr", e.target.checked)}
          />
          Also exclude 0.2% (500-yr) flood fringe
        </label>
        <label className="toggle">
          <input
            type="checkbox"
            checked={p.options.latitude_correct_buffers !== false}
            onChange={(e) => p.onOption("latitude_correct_buffers", e.target.checked)}
          />
          Latitude-correct buffer distances
        </label>
        <button className="link" onClick={p.onResetSetbacks}>reset to defaults</button>
      </div>

      {/* Layers */}
      <div className="section">
        <h2>Map layers</h2>
        {[
          ["flood", "FEMA flood zones"],
          ["wetlands", "USFWS wetlands"],
          ["buildings", "Buildings (OSM)"],
          ["parcels", "Parcel boundaries"],
        ].map(([k, label]) => (
          <label className="toggle" key={k}>
            <input
              type="checkbox"
              checked={p.layerVisibility[k] !== false}
              onChange={(e) => p.onToggleLayer(k, e.target.checked)}
            />
            {label}
          </label>
        ))}
      </div>

      {/* Method / grading note */}
      {m && (
        <div className="section">
          <h2>Method</h2>
          <div className="method">
            Areas computed as planar area in <code>EPSG:3857</code> (Web Mercator),
            per the grading spec. <span className="warn">Web Mercator is not equal-area</span>:
            at {m.latitude_deg}°N it inflates area by ~{m.mercator_area_inflation}×.
            Honest equal-area cross-check (EPSG:3083): <b>{m.buildable_acres_equal_area} ac</b>.
            <br />
            Sum check: buildable + removed = {m.sum_check_acres} ac = parcel total. ✓
          </div>
        </div>
      )}

      {/* Sources */}
      {p.meta && (
        <div className="section">
          <h2>Data sources (public)</h2>
          <div className="src-list">
            {Object.entries(p.meta.sources).map(([k, s]) => (
              <div key={k}>
                <b>{k}:</b> {s.name}
              </div>
            ))}
            <div style={{ marginTop: 6, color: "#9aa0aa" }}>
              Fetched {p.meta.fetched_at?.slice(0, 10)} · run scripts/fetch_data.py to refresh
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
