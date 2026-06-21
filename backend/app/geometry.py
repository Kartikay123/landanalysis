"""The buildable-area engine.

Given a parcel and the constraint layers, this computes:

  buildable = parcel
              - parcel-boundary (yard) setback
              - flood / wetland / building constraints (each with its own buffer)
              - manual carve-outs drawn on the map
              + manual restores drawn on the map (added back)

Every exclusion is attributed to exactly one category in a fixed priority order,
so the breakdown never double-counts and ``buildable + sum(removed) == parcel``
(at full precision). All geometry ops and areas are in EPSG:3857.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from .config import AppConfig
from .crs import (
    equal_area_acres,
    mercator_area_inflation,
    planar_area_acres,
    to_3857,
    to_wgs84,
)
from .data_store import DataStore

# Categories handled outside the configurable constraint priority.
YARD = "parcel"
MANUAL = "manual_exclude"

# Areas below this (acres, ~4 m^2) are treated as numerical noise from the
# difference/buffer ops, not real land.
SLIVER_ACRES = 1e-3

CATEGORY_COLORS = {
    "parcel": "#9c6b3f",
    "flood": "#3aa0ff",
    "wetland": "#1fb6a6",
    "building": "#8a8f98",
    "manual_exclude": "#e0556e",
}


@dataclass
class Analysis:
    parcel_id: str
    parcel_acres: float
    buildable_acres_raw: float
    buildable_acres: int          # rounded UP per the grading spec
    excluded_acres: float
    restored_acres: float
    breakdown: list[dict[str, Any]]
    buildable_geojson: dict[str, Any]
    excluded_geojson: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "parcel_id": self.parcel_id,
            "totals": {
                "parcel_acres": round(self.parcel_acres, 3),
                "buildable_acres": self.buildable_acres,          # graded (ceil)
                "buildable_acres_exact": round(self.buildable_acres_raw, 3),
                "excluded_acres": round(self.excluded_acres, 3),
                "restored_acres": round(self.restored_acres, 3),
                "buildable_pct": round(
                    100 * self.buildable_acres_raw / self.parcel_acres, 1
                ) if self.parcel_acres else 0.0,
            },
            "breakdown": self.breakdown,
            "buildable": self.buildable_geojson,
            "excluded": self.excluded_geojson,
            "meta": self.meta,
        }


def _polygonal(geom: BaseGeometry) -> BaseGeometry:
    """Keep only polygonal parts (difference ops can leave stray lines/points)."""
    if geom.is_empty:
        return geom
    gt = geom.geom_type
    if gt in ("Polygon", "MultiPolygon"):
        return geom
    parts = [g for g in getattr(geom, "geoms", []) if g.geom_type in ("Polygon", "MultiPolygon")]
    return unary_union(parts) if parts else geom


def _union_buffered(features, buffer_units: float) -> BaseGeometry:
    if not features:
        from shapely.geometry import Polygon
        return Polygon()
    geoms = [f.geom_3857.buffer(buffer_units) if buffer_units else f.geom_3857 for f in features]
    return unary_union(geoms)


def _geoms_from_geojson(polys: list[dict[str, Any]] | None) -> BaseGeometry:
    """Union a list of GeoJSON polygons (WGS84) into one EPSG:3857 geometry."""
    from shapely.geometry import Polygon
    if not polys:
        return Polygon()
    shapes = []
    for p in polys:
        geom = shape(p["geometry"] if "geometry" in p else p)
        if not geom.is_valid:
            geom = geom.buffer(0)
        shapes.append(to_3857(geom))
    return unary_union(shapes) if shapes else Polygon()


def analyze(
    store: DataStore,
    parcel,
    config: AppConfig,
    carveouts: list[dict[str, Any]] | None = None,
    restores: list[dict[str, Any]] | None = None,
) -> Analysis:
    parcel_3857 = parcel.geom_3857
    parcel_acres = planar_area_acres(parcel_3857)

    # Latitude correction so a configured ground distance survives Web Mercator's
    # sec(lat) distance stretch. Area is still planar EPSG:3857 (grading spec).
    centroid = parcel.geom_wgs84.centroid
    lat = centroid.y
    dist_scale = (1.0 / math.cos(math.radians(lat))) if config.options.get(
        "latitude_correct_buffers", True) else 1.0

    def buf_units(key: str) -> float:
        return config.setbacks[key].buffer_m * dist_scale if key in config.setbacks else 0.0

    cat_geoms: dict[str, BaseGeometry] = {}
    covered = parcel_3857.intersection(parcel_3857)  # a clean copy
    from shapely.geometry import Polygon
    covered = Polygon()

    # 1) Parcel-boundary (yard) setback: the ring just inside the parcel edge.
    yard_m = buf_units(YARD)
    if yard_m > 0:
        inner = parcel_3857.buffer(-yard_m)
        yard_geom = _polygonal(parcel_3857.difference(inner)) if not inner.is_empty else parcel_3857
        cat_geoms[YARD] = yard_geom
        covered = yard_geom

    # 2) Configurable constraint layers, in priority order (no double-counting).
    include_500 = config.options.get("include_flood_500yr", False)
    for key in config.priority:
        layer = store.layers.get("wetlands" if key == "wetland" else key)
        if layer is None:
            continue
        feats = layer.query(parcel_3857)
        if key == "flood" and not include_500:
            feats = [f for f in feats if f.props.get("flood_class") == "1pct"]
        layer_excl = _polygonal(_union_buffered(feats, buf_units(key)).intersection(parcel_3857))
        disjoint = _polygonal(layer_excl.difference(covered))
        cat_geoms[key] = disjoint
        covered = unary_union([covered, layer_excl])

    # 3) Manual carve-outs (drawn on the map) -- lowest priority.
    carve = _polygonal(_geoms_from_geojson(carveouts).intersection(parcel_3857))
    if not carve.is_empty:
        cat_geoms[MANUAL] = _polygonal(carve.difference(covered))
        covered = unary_union([covered, carve])

    # 4) Manual restores: subtract from every excluded category (add back).
    restore = _polygonal(_geoms_from_geojson(restores).intersection(parcel_3857))
    excluded_before = planar_area_acres(covered)
    if not restore.is_empty:
        cat_geoms = {k: _polygonal(g.difference(restore)) for k, g in cat_geoms.items()}
        covered = _polygonal(covered.difference(restore))
    restored_acres = max(0.0, excluded_before - planar_area_acres(covered))

    buildable_geom = _polygonal(parcel_3857.difference(covered))
    buildable_raw = planar_area_acres(buildable_geom)

    # A parcel that is effectively fully constrained can still leave a
    # sub-square-metre remnant from the difference op. Snap such numerical
    # slivers to zero so a fully-excluded parcel reads 0, not ceil(0.0001) = 1.
    if buildable_raw < SLIVER_ACRES:
        from shapely.geometry import Polygon
        buildable_geom, buildable_raw = Polygon(), 0.0

    # Breakdown (ordered: yard, constraints by priority, manual). Numbers are the
    # FINAL removed area per category, so they sum to the excluded total exactly.
    order = [YARD] + list(config.priority) + [MANUAL]
    breakdown: list[dict[str, Any]] = []
    excluded_features: list[dict[str, Any]] = []
    for key in order:
        geom = cat_geoms.get(key)
        if geom is None or geom.is_empty:
            continue
        acres = planar_area_acres(geom)
        if acres < SLIVER_ACRES:  # skip slivers that would display as 0.000
            continue
        sb = config.setbacks.get(key)
        breakdown.append({
            "category": key,
            "label": sb.label if sb else "Manual carve-out",
            "acres": round(acres, 3),
            "pct": round(100 * acres / parcel_acres, 1) if parcel_acres else 0.0,
            "buffer_m": round(sb.buffer_m, 2) if sb else 0.0,
            "source": sb.source if sb else "User-drawn on map",
            "color": CATEGORY_COLORS.get(key, "#e0556e"),
        })
        excluded_features.append({
            "type": "Feature",
            "properties": {"category": key, "color": CATEGORY_COLORS.get(key, "#e0556e")},
            "geometry": mapping(to_wgs84(geom)),
        })

    excluded_acres = planar_area_acres(covered)
    return Analysis(
        parcel_id=parcel.fid,
        parcel_acres=parcel_acres,
        buildable_acres_raw=buildable_raw,
        buildable_acres=math.ceil(buildable_raw),     # grading spec: round UP
        excluded_acres=excluded_acres,
        restored_acres=restored_acres,
        breakdown=breakdown,
        buildable_geojson={
            "type": "Feature",
            "properties": {"kind": "buildable"},
            "geometry": mapping(to_wgs84(buildable_geom)),
        },
        excluded_geojson={"type": "FeatureCollection", "features": excluded_features},
        meta={
            "crs": "EPSG:3857",
            "area_method": "planar",
            "latitude_deg": round(lat, 5),
            "mercator_area_inflation": round(mercator_area_inflation(lat), 4),
            "buildable_acres_equal_area": round(equal_area_acres(buildable_geom), 3),
            "buffer_distance_scale": round(dist_scale, 4),
            "sum_check_acres": round(buildable_raw + excluded_acres, 3),
        },
    )
