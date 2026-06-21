"""In-memory store for the GeoJSON layers, with a spatial index per layer.

Layers are loaded once at startup. For each feature we keep both the WGS84
geometry (for returning to the map) and a precomputed EPSG:3857 geometry (for
analysis), plus a normalized, display-friendly property dict. An STRtree per
constraint layer turns "which constraints touch this parcel?" into a fast
bounding-box lookup instead of a linear scan -- the key to staying responsive
as the constraint layers grow.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from shapely import STRtree
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from .crs import planar_area_acres, to_3857


@dataclass
class Feature:
    fid: str
    geom_wgs84: BaseGeometry
    geom_3857: BaseGeometry
    props: dict[str, Any]


def _valid(geom: BaseGeometry) -> BaseGeometry:
    """Repair self-intersecting / bowtie geometries that are common in real data."""
    if geom.is_valid:
        return geom
    return geom.buffer(0)


def _normalize_parcel(p: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    fid = str(p.get("OBJECTID_1") or p.get("OBJECTID") or p.get("PROP_ID"))
    situs = p.get("SITUS")
    label = f"#{p.get('PROP_ID')}" if p.get("PROP_ID") else f"Parcel {fid}"
    if situs:
        label = f"{situs} (#{p.get('PROP_ID')})" if p.get("PROP_ID") else str(situs)
    return fid, {
        "prop_id": p.get("PROP_ID"),
        "situs": situs,
        "zoning": p.get("ZONING"),
        "land_value": p.get("LAND_VALUE"),
        "label": label,
    }


def _normalize_flood(p: dict[str, Any]) -> dict[str, Any]:
    is_sfha = str(p.get("SFHA_TF", "")).upper() == "T"
    return {
        "fld_zone": p.get("FLD_ZONE"),
        "flood_class": "1pct" if is_sfha else "0.2pct",
        "label": p.get("esri_symbology") or p.get("FLD_ZONE") or "Flood hazard",
    }


def _normalize_wetland(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "wetland_type": p.get("WETLAND_TYPE"),
        "attribute": p.get("ATTRIBUTE"),
        "label": p.get("WETLAND_TYPE") or "Wetland",
    }


def _normalize_building(p: dict[str, Any]) -> dict[str, Any]:
    return {"osm_id": p.get("osm_id"), "label": p.get("name") or p.get("building") or "Building"}


_NORMALIZERS = {
    "flood": _normalize_flood,
    "wetlands": _normalize_wetland,
    "buildings": _normalize_building,
}


class Layer:
    """A constraint layer with a bounding-box spatial index."""

    def __init__(self, name: str, features: list[Feature]):
        self.name = name
        self.features = features
        self._geoms = [f.geom_3857 for f in features]
        self._tree = STRtree(self._geoms) if features else None

    def query(self, geom_3857: BaseGeometry) -> list[Feature]:
        """Features whose bounding box intersects ``geom_3857`` (fast pre-filter)."""
        if not self._tree:
            return []
        return [self.features[i] for i in self._tree.query(geom_3857)]


class DataStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.parcels: dict[str, Feature] = {}
        self.layers: dict[str, Layer] = {}
        self.meta: dict[str, Any] = {}
        self._load()

    def _read_fc(self, name: str) -> list[dict[str, Any]]:
        path = self.data_dir / f"{name}.geojson"
        if not path.exists():
            return []
        return json.loads(path.read_text()).get("features", [])

    def _load(self) -> None:
        meta_path = self.data_dir / "meta.json"
        if meta_path.exists():
            self.meta = json.loads(meta_path.read_text())

        # Parcels (keyed by id)
        for f in self._read_fc("parcels"):
            if not f.get("geometry"):
                continue
            g = _valid(shape(f["geometry"]))
            if g.is_empty:
                continue
            fid, props = _normalize_parcel(f.get("properties", {}))
            g3857 = to_3857(g)
            props["area_acres"] = round(planar_area_acres(g3857), 3)
            self.parcels[fid] = Feature(fid, g, g3857, props)

        # Constraint layers
        for name, normalizer in _NORMALIZERS.items():
            feats: list[Feature] = []
            for i, f in enumerate(self._read_fc(name)):
                if not f.get("geometry"):
                    continue
                g = _valid(shape(f["geometry"]))
                if g.is_empty:
                    continue
                feats.append(Feature(f"{name}-{i}", g, to_3857(g), normalizer(f.get("properties", {}))))
            self.layers[name] = Layer(name, feats)

    # -- accessors -----------------------------------------------------------
    def parcel(self, fid: str) -> Feature | None:
        return self.parcels.get(str(fid))

    def parcels_in_bbox(self, bbox: tuple[float, float, float, float] | None,
                        limit: int | None = None) -> Iterable[Feature]:
        if bbox is None:
            items = list(self.parcels.values())
        else:
            from shapely.geometry import box
            qbox = box(*bbox)
            items = [f for f in self.parcels.values() if f.geom_wgs84.intersects(qbox)]
        return items[:limit] if limit else items

    def counts(self) -> dict[str, int]:
        return {"parcels": len(self.parcels), **{k: len(v.features) for k, v in self.layers.items()}}
