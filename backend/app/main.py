"""FastAPI app for the Buildable Land Analysis service."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from shapely.geometry import mapping

from .config import AppConfig, data_dir
from .data_store import DataStore
from .geometry import CATEGORY_COLORS, analyze
from .models import AnalyzeRequest

app = FastAPI(title="Buildable Land Analysis", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STORE = DataStore(data_dir())
CONFIG = AppConfig.load()


def _pick_default_parcel() -> str | None:
    """A parcel that shows the analysis off: largest one that overlaps a real
    constraint (1% flood or wetland preferred, then buildings)."""
    best, best_score = None, -1.0
    for f in STORE.parcels.values():
        g = f.geom_3857
        flood = any(c.props.get("flood_class") == "1pct"
                    for c in STORE.layers["flood"].query(g) if c.geom_3857.intersects(g))
        wet = any(c.geom_3857.intersects(g) for c in STORE.layers["wetlands"].query(g))
        bld = any(c.geom_3857.intersects(g) for c in STORE.layers["buildings"].query(g))
        if not (flood or wet):
            continue
        score = f.props["area_acres"] * (2 * flood + 2 * wet + bld + 1)
        if score > best_score:
            best, best_score = f.fid, score
    return best


DEFAULT_PARCEL = _pick_default_parcel()


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "counts": STORE.counts()}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    bbox = STORE.meta.get("aoi_bbox_4326")
    center = None
    if bbox:
        center = [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2]
    return {
        "aoi_bbox": bbox,
        "center": center,
        "counts": STORE.counts(),
        "sources": STORE.meta.get("sources", {}),
        "fetched_at": STORE.meta.get("fetched_at_utc"),
        "default_parcel_id": DEFAULT_PARCEL,
        "setbacks": {
            k: {"buffer_m": s.buffer_m, "label": s.label, "source": s.source}
            for k, s in CONFIG.setbacks.items()
        },
        "priority": CONFIG.priority,
        "options": CONFIG.options,
        "category_colors": CATEGORY_COLORS,
    }


def _bbox_arg(bbox: str | None) -> tuple[float, float, float, float] | None:
    if not bbox:
        return None
    try:
        parts = tuple(float(x) for x in bbox.split(","))
        if len(parts) != 4:
            raise ValueError
        return parts  # type: ignore[return-value]
    except ValueError:
        raise HTTPException(400, "bbox must be 'minLon,minLat,maxLon,maxLat'")


@app.get("/api/parcels")
def parcels(bbox: str | None = Query(None), limit: int | None = Query(None)) -> dict[str, Any]:
    feats = []
    for f in STORE.parcels_in_bbox(_bbox_arg(bbox), limit):
        feats.append({
            "type": "Feature",
            "id": f.fid,
            "properties": {"id": f.fid, **f.props},
            "geometry": mapping(f.geom_wgs84),
        })
    return {"type": "FeatureCollection", "features": feats}


@app.get("/api/layers/{name}")
def layer(name: str, bbox: str | None = Query(None)) -> dict[str, Any]:
    if name not in STORE.layers:
        raise HTTPException(404, f"unknown layer '{name}'")
    box_arg = _bbox_arg(bbox)
    from shapely.geometry import box as shp_box
    qbox = shp_box(*box_arg) if box_arg else None
    feats = []
    for f in STORE.layers[name].features:
        if qbox is not None and not f.geom_wgs84.intersects(qbox):
            continue
        feats.append({
            "type": "Feature",
            "id": f.fid,
            "properties": {**f.props, "color": CATEGORY_COLORS.get(
                "wetland" if name == "wetlands" else name, "#888")},
            "geometry": mapping(f.geom_wgs84),
        })
    return {"type": "FeatureCollection", "features": feats}


@app.post("/api/analyze")
def analyze_endpoint(req: AnalyzeRequest) -> dict[str, Any]:
    parcel = STORE.parcel(req.parcel_id)
    if parcel is None:
        raise HTTPException(404, f"unknown parcel '{req.parcel_id}'")
    cfg = CONFIG.with_overrides(req.setbacks, req.options)
    result = analyze(STORE, parcel, cfg, carveouts=req.carveouts, restores=req.restores)
    return result.to_dict()


# --- Serve the built frontend (single-process production mode) --------------
_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/")
    def _index() -> FileResponse:
        return FileResponse(_DIST / "index.html")
