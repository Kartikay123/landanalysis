#!/usr/bin/env python3
"""Fetch real public GIS data for the Buildable Land Analysis app.

All sources are free / public (no API keys, nothing paid):

  * Parcels   - Travis Central Appraisal District (TCAD), via the official
                "EXTERNAL_tcad_parcel" feature service hosted on ArcGIS Online.
  * Wetlands  - USFWS National Wetlands Inventory (NWI), served by Esri's
                Living Atlas "USA_Wetlands" feature service.
  * Flood     - FEMA National Flood Hazard Layer (NFHL), served by Esri's
                "USA_Flood_Hazard_Reduced_Set" feature service.
  * Buildings - OpenStreetMap building footprints, via the Overpass API.

Everything is fetched as / converted to GeoJSON in EPSG:4326 and written to
``data/``. The app reads those files directly, so a clean checkout runs offline
against the committed sample. Re-run this script to refresh the sample or to
pull a larger area for performance testing:

    python scripts/fetch_data.py --bbox -97.730 30.232 -97.710 30.250
    python scripts/fetch_data.py --bbox -97.78 30.18 -97.70 30.24 --out data_large

The default bbox is a ~2 km tile of east Austin straddling the Colorado River,
chosen because it has a manageable parcel count with a genuine mix of wetland
and flood constraints (good for a demo) while staying small enough to commit.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import requests
from shapely.geometry import box, shape
from shapely.geometry import mapping as shp_mapping

# --- Source endpoints -------------------------------------------------------
TCAD_PARCELS = (
    "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/"
    "EXTERNAL_tcad_parcel/FeatureServer/0/query"
)
ESRI = "https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services"
USA_WETLANDS = f"{ESRI}/USA_Wetlands/FeatureServer/0/query"
USA_FLOOD = f"{ESRI}/USA_Flood_Hazard_Reduced_Set_gdb/FeatureServer/0/query"
OVERPASS = "https://overpass-api.de/api/interpreter"

# Default area of interest: (min_lon, min_lat, max_lon, max_lat)
DEFAULT_BBOX = (-97.730, 30.232, -97.710, 30.250)

UA = "BuildableLandAnalysis/1.0 (FSE take-home; contact: applicant)"


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    return s


def fetch_arcgis(
    sess: requests.Session,
    url: str,
    bbox: tuple[float, float, float, float],
    out_fields: str = "*",
    page: int = 1000,
) -> list[dict[str, Any]]:
    """Page through an ArcGIS Feature Service query, returning GeoJSON features."""
    features: list[dict[str, Any]] = []
    offset = 0
    while True:
        params = {
            "where": "1=1",
            "geometry": ",".join(map(str, bbox)),
            "geometryType": "esriGeometryEnvelope",
            "inSR": 4326,
            "outSR": 4326,
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": out_fields,
            "returnGeometry": "true",
            "resultOffset": offset,
            "resultRecordCount": page,
            "f": "geojson",
        }
        for attempt in range(4):
            try:
                r = sess.get(url, params=params, timeout=60)
                r.raise_for_status()
                payload = r.json()
                break
            except Exception as exc:  # noqa: BLE001 - retry transient failures
                if attempt == 3:
                    raise
                print(f"    retry {attempt + 1} after error: {exc}", file=sys.stderr)
                time.sleep(2 * (attempt + 1))
        batch = payload.get("features", [])
        features.extend(batch)
        # ArcGIS sets this flag when more records remain than the page returned.
        if payload.get("exceededTransferLimit") and batch:
            offset += len(batch)
            continue
        if len(batch) == page:
            offset += len(batch)
            continue
        break
    return features


def fetch_osm_buildings(
    sess: requests.Session, bbox: tuple[float, float, float, float]
) -> list[dict[str, Any]]:
    """Fetch OSM building footprints (ways) and convert them to GeoJSON polygons."""
    min_lon, min_lat, max_lon, max_lat = bbox
    q = (
        f"[out:json][timeout:90];"
        f'(way["building"]({min_lat},{min_lon},{max_lat},{max_lon}););'
        f"out geom;"
    )
    r = sess.post(OVERPASS, data={"data": q}, timeout=120)
    r.raise_for_status()
    elements = r.json().get("elements", [])
    feats: list[dict[str, Any]] = []
    for el in elements:
        geom = el.get("geometry")
        if el.get("type") != "way" or not geom or len(geom) < 4:
            continue
        ring = [[pt["lon"], pt["lat"]] for pt in geom]
        if ring[0] != ring[-1]:
            ring.append(ring[0])  # close the ring
        feats.append(
            {
                "type": "Feature",
                "properties": {
                    "osm_id": el.get("id"),
                    "building": el.get("tags", {}).get("building", "yes"),
                    "name": el.get("tags", {}).get("name"),
                },
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
        )
    return feats


def clip_to_aoi(
    feats: list[dict[str, Any]],
    bbox: tuple[float, float, float, float],
    pad_deg: float = 0.003,
) -> list[dict[str, Any]]:
    """Clip features to a padded AOI box.

    Constraint polygons from regional layers (a single floodplain can span miles
    of river) are clipped so the committed sample stays small and the map stays
    legible. ~0.003 deg of padding (~300 m) keeps edge buffers sensible.
    """
    clip = box(bbox[0] - pad_deg, bbox[1] - pad_deg, bbox[2] + pad_deg, bbox[3] + pad_deg)
    out: list[dict[str, Any]] = []
    for f in feats:
        try:
            g = shape(f["geometry"])
        except Exception:  # noqa: BLE001 - skip unreadable geometries
            continue
        if not g.is_valid:
            g = g.buffer(0)
        g = g.intersection(clip)
        if g.is_empty:
            continue
        out.append({**f, "geometry": shp_mapping(g)})
    return out


def write_layer(out_dir: Path, name: str, feats: list[dict[str, Any]]) -> int:
    fc = {"type": "FeatureCollection", "features": feats}
    (out_dir / f"{name}.geojson").write_text(json.dumps(fc))
    return len(feats)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        metavar=("MIN_LON", "MIN_LAT", "MAX_LON", "MAX_LAT"),
        default=DEFAULT_BBOX,
    )
    ap.add_argument("--out", default="data", help="output directory")
    ap.add_argument("--no-buildings", action="store_true", help="skip OSM buildings")
    args = ap.parse_args()

    bbox = tuple(args.bbox)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    sess = _session()

    print(f"Area of interest (lon/lat): {bbox}")
    counts: dict[str, int] = {}

    print("Fetching TCAD parcels ...")
    counts["parcels"] = write_layer(out_dir, "parcels", fetch_arcgis(sess, TCAD_PARCELS, bbox))
    print(f"  parcels: {counts['parcels']}")

    print("Fetching USFWS NWI wetlands ...")
    wet = clip_to_aoi(fetch_arcgis(sess, USA_WETLANDS, bbox), bbox)
    counts["wetlands"] = write_layer(out_dir, "wetlands", wet)
    print(f"  wetlands: {counts['wetlands']}")

    print("Fetching FEMA flood hazard zones ...")
    flood = clip_to_aoi(fetch_arcgis(sess, USA_FLOOD, bbox), bbox)
    counts["flood"] = write_layer(out_dir, "flood", flood)
    print(f"  flood: {counts['flood']}")

    if not args.no_buildings:
        print("Fetching OSM building footprints ...")
        try:
            bld = clip_to_aoi(fetch_osm_buildings(sess, bbox), bbox)
            counts["buildings"] = write_layer(out_dir, "buildings", bld)
            print(f"  buildings: {counts['buildings']}")
        except Exception as exc:  # noqa: BLE001 - buildings are an optional layer
            print(f"  buildings: FAILED ({exc}); continuing without them", file=sys.stderr)
            write_layer(out_dir, "buildings", [])
            counts["buildings"] = 0

    meta = {
        "aoi_bbox_4326": list(bbox),
        "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "counts": counts,
        "sources": {
            "parcels": {"name": "TCAD parcels", "url": TCAD_PARCELS},
            "wetlands": {"name": "USFWS NWI (Esri USA_Wetlands)", "url": USA_WETLANDS},
            "flood": {"name": "FEMA NFHL (Esri USA_Flood_Hazard)", "url": USA_FLOOD},
            "buildings": {"name": "OpenStreetMap buildings (Overpass)", "url": OVERPASS},
        },
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"\nWrote layers + meta.json to {out_dir}/")


if __name__ == "__main__":
    main()
