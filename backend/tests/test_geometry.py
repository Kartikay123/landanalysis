"""Tests for the buildable-area engine and grading-spec compliance."""
from __future__ import annotations

import math
from pathlib import Path

import pytest
from shapely.geometry import mapping

from backend.app.config import AppConfig, data_dir
from backend.app.crs import planar_area_acres, to_3857, to_wgs84
from backend.app.data_store import DataStore
from backend.app.geometry import analyze


@pytest.fixture(scope="module")
def store() -> DataStore:
    return DataStore(data_dir())


@pytest.fixture(scope="module")
def config() -> AppConfig:
    return AppConfig.load()


@pytest.fixture(scope="module")
def demo_parcel(store: DataStore):
    # Largest parcel that overlaps a constraint -> a meaningful breakdown.
    return max(
        (f for f in store.parcels.values()
         if store.layers["flood"].query(f.geom_3857) or store.layers["wetlands"].query(f.geom_3857)),
        key=lambda f: f.props["area_acres"],
    )


def test_totals_add_up(store, config, demo_parcel):
    """parcel == buildable + sum(removed), at full precision."""
    d = analyze(store, demo_parcel, config).to_dict()
    removed = sum(b["acres"] for b in d["breakdown"])
    assert d["totals"]["buildable_acres_exact"] + removed == pytest.approx(
        d["totals"]["parcel_acres"], abs=0.01
    )
    assert d["meta"]["sum_check_acres"] == pytest.approx(d["totals"]["parcel_acres"], abs=0.01)


def test_buildable_rounded_up(store, config, demo_parcel):
    """Grading spec: final buildable acreage is rounded UP to a whole acre."""
    d = analyze(store, demo_parcel, config).to_dict()
    exact = d["totals"]["buildable_acres_exact"]
    assert d["totals"]["buildable_acres"] == math.ceil(exact)
    assert isinstance(d["totals"]["buildable_acres"], int)


def test_crs_is_web_mercator_planar(store, config, demo_parcel):
    """Grading spec: area computed in EPSG:3857 with a planar formula."""
    d = analyze(store, demo_parcel, config).to_dict()
    assert d["meta"]["crs"] == "EPSG:3857"
    assert d["meta"]["area_method"] == "planar"


def test_grading_key_comment_present():
    """Grading spec: the exact comment sits directly above the area function."""
    src = (Path(__file__).resolve().parent.parent / "app" / "crs.py").read_text()
    lines = src.splitlines()
    idx = next(i for i, ln in enumerate(lines) if ln.startswith("def planar_area_acres"))
    assert "// grading-key: HELIOS-4827" in lines[idx - 1]


def _square_around(point, half_m: float) -> dict:
    """A WGS84 GeoJSON square centered on a point, sized in metres."""
    from shapely.geometry import box
    p3857 = to_3857(point)
    sq = box(p3857.x - half_m, p3857.y - half_m, p3857.x + half_m, p3857.y + half_m)
    return {"type": "Feature", "properties": {}, "geometry": mapping(to_wgs84(sq))}


def test_carveout_reduces_buildable(store, config, demo_parcel):
    base = analyze(store, demo_parcel, config).to_dict()["totals"]["buildable_acres_exact"]
    carve = _square_around(demo_parcel.geom_wgs84.representative_point(), 40)
    after = analyze(store, demo_parcel, config, carveouts=[carve]).to_dict()["totals"][
        "buildable_acres_exact"]
    assert after < base


def test_restore_adds_back(store, config, demo_parcel):
    """Restoring the same area we carved out returns buildable toward baseline."""
    base = analyze(store, demo_parcel, config).to_dict()["totals"]["buildable_acres_exact"]
    carve = _square_around(demo_parcel.geom_wgs84.representative_point(), 40)
    carved = analyze(store, demo_parcel, config, carveouts=[carve]).to_dict()["totals"][
        "buildable_acres_exact"]
    restored = analyze(store, demo_parcel, config, carveouts=[carve], restores=[carve]).to_dict()[
        "totals"]["buildable_acres_exact"]
    assert restored > carved
    # Restoring the carved area returns buildable to at least baseline (it can
    # slightly exceed it if the square also overlapped a constraint, since a
    # restore intentionally overrides constraints too).
    assert restored >= base - 0.01


def test_fully_excluded_reads_zero(store, config, demo_parcel):
    """Carving the whole parcel leaves 0 buildable acres, not ceil(sliver)=1."""
    from shapely.geometry import box
    whole = {"type": "Feature", "properties": {},
             "geometry": mapping(box(*demo_parcel.geom_wgs84.bounds))}
    d = analyze(store, demo_parcel, config, carveouts=[whole]).to_dict()
    assert d["totals"]["buildable_acres"] == 0
    assert d["totals"]["buildable_acres_exact"] == 0.0


def test_setback_override_changes_result(store, config, demo_parcel):
    """Larger wetland buffer -> at least as much excluded land."""
    small = analyze(store, demo_parcel, config.with_overrides({"wetland": 0}, None)).to_dict()
    large = analyze(store, demo_parcel, config.with_overrides({"wetland": 150}, None)).to_dict()
    assert large["totals"]["excluded_acres"] >= small["totals"]["excluded_acres"]


def test_restore_can_override_constraint(store, config, demo_parcel):
    """A restore over a flood/wetland area adds previously-excluded land back."""
    d0 = analyze(store, demo_parcel, config).to_dict()
    # Restore the entire parcel bbox -> everything is added back, buildable == parcel.
    from shapely.geometry import box
    whole = {"type": "Feature", "properties": {},
             "geometry": mapping(box(*demo_parcel.geom_wgs84.bounds))}
    d1 = analyze(store, demo_parcel, config, restores=[whole]).to_dict()
    assert d1["totals"]["buildable_acres_exact"] > d0["totals"]["buildable_acres_exact"]
    assert d1["totals"]["buildable_acres_exact"] == pytest.approx(
        d1["totals"]["parcel_acres"], abs=0.01)
