# Buildable Land Analysis — approach & decisions

## What it does

Given a parcel and a set of constraint layers, the app computes the **buildable
area** — the part of the parcel left after removing regulatory setbacks and
physical/environmental constraints — and presents it on an interactive map with a
breakdown of what was removed and why. A user can then refine the result by
drawing **carve-out** (exclude) and **restore** (add-back) polygons, and can
change any setback distance and re-run, all live.

I scoped a ~2 km tile of **east Austin, Texas** straddling the Colorado River.
It's small enough to commit and run offline, but real enough to be messy: 303
TCAD parcels with null-riddled attributes, real FEMA flood zones along the river,
NWI wetlands, and ~900 OSM building footprints.

## The buildable model

The engine ([`backend/app/geometry.py`](backend/app/geometry.py)) works entirely
in EPSG:3857 and computes:

```
buildable = parcel
            − parcel-boundary (yard) setback        (inward buffer of the edge)
            − flood / wetland / building constraints (each clipped to the parcel,
                                                       each with its own buffer)
            − manual carve-outs
            + manual restores                        (subtracted from the excluded set)
```

Two design points worth calling out:

- **The breakdown never double-counts.** Constraints are applied in a fixed
  priority order (`flood → wetland → building`, after the yard setback, with
  manual carve-outs last). Each category is credited only with the area *not
  already removed* by a higher-priority category. So the rows always satisfy
  `buildable + Σ(removed) = parcel` exactly — the app surfaces this `sum_check`
  in the response and a unit test asserts it. Overlap order is configurable.
- **Restore overrides constraints.** A restore polygon is subtracted from the
  *excluded* set, so it adds land back even where a flood zone or wetland buffer
  had removed it — matching the real workflow ("I have a variance / this mapped
  wetland is wrong, count it as buildable"). Restoring already-buildable land is a
  no-op.

Selecting a parcel, dragging a slider, or finishing a drawn polygon fires a
debounced `POST /api/analyze`; the backend is the single source of truth so the
totals are always consistent.

## Data choices & sources

The assignment required parcels (TNRIS) and wetlands (USFWS NWI), and invited
other constraints. I added FEMA flood and OSM buildings because they're the
constraints that most often actually bind on a real parcel.

| Layer | Source | Why / notes |
| --- | --- | --- |
| **Parcels** | Travis Central Appraisal District (TCAD), hosted on ArcGIS Online | TCAD is the authoritative parcel fabric aggregated into TxGIO/TNRIS. Real attributes are sparse (`ZONING`, `LAND_VALUE` mostly null) — handled gracefully. |
| **Wetlands** | USFWS National Wetlands Inventory, via Esri Living Atlas `USA_Wetlands` | The NWI is *the* federal wetlands layer (Cowardin classes: Riverine, Freshwater Emergent, Lake here). |
| **Flood** | FEMA National Flood Hazard Layer, via Esri `USA_Flood_Hazard` | I distinguish the **1% annual-chance** SFHA (`SFHA_TF = T`, zones A/AE) — the "100-year floodplain" — from the 0.2% (500-yr) fringe, which is an optional, off-by-default constraint. |
| **Buildings** | OpenStreetMap footprints (Overpass API) | "Existing buildings" is named in the brief; OSM has good coverage for Austin. |

I fetch the FEMA/USFWS data from **Esri Living Atlas** rather than the FEMA/USFWS
servers directly: the `.gov` ArcGIS endpoints were intermittently returning 500s
from my network, while the Living Atlas mirrors the same authoritative data and
was reliable. `scripts/fetch_data.py` documents every endpoint and is fully
parameterized by bounding box, so the dataset is reproducible.

## Setback choices & sources

Distances live in [`backend/config.yaml`](backend/config.yaml) (metres) and are
also editable live from the map sliders or per `POST /api/analyze` request. The
brief asked for *reasoning and sources over exact figures* — these are sensible,
sourced defaults, not site-specific legal values.

| Constraint | Default | Reasoning / source |
| --- | --- | --- |
| Parcel boundary (yard) | **25 ft / 7.62 m** | Typical municipal front-yard setback (commonly 15–25 ft). Applied as a uniform inward buffer — a deliberate simplification; real zoning has distinct front/side/rear values and depends on the zoning district. |
| Wetland buffer | **100 ft / 30.48 m** | Vegetated wetland buffers in the ecological literature (e.g. Castelle et al., 1994) and many municipal ordinances fall in the 50–100 ft range; 100 ft is a conservative default. |
| FEMA floodplain | **0 ft extra** | The mapped 1% SFHA polygon *is* the constraint. NFIP development is regulated within the SFHA; rather than add an arbitrary buffer I exclude the zone itself and leave the buffer configurable (freeboard/elevation is a design response, not a footprint change). |
| Existing buildings | **10 ft / 3.05 m** | Fire-separation / side-yard distances are commonly ~5–10 ft (IBC fire separation, zoning side yards). |

## Grading-spec compliance — and the accuracy caveat

The autograder requires three things, all implemented exactly:

1. **All areas in EPSG:3857, planar formula, no reprojection.** Every acreage in
   the app flows through one function, `planar_area_acres`
   ([`backend/app/crs.py`](backend/app/crs.py)), which takes Shapely's planar area
   of the Web-Mercator geometry. Nothing is reprojected to an equal-area CRS for
   the graded number.
2. **Buildable acreage rounded up** to the nearest whole acre (`math.ceil`).
3. The exact comment **`// grading-key: HELIOS-4827`** sits directly above that
   function (and is mirrored above the client-side `planarAreaAcres` in
   [`frontend/src/lib/area.ts`](frontend/src/lib/area.ts), where `//` is native).

**Why I'd flag this in real life.** Web Mercator is *conformal, not equal-area*;
its area scale factor is `sec²(latitude)`. At this site (~30.24° N) that inflates
every area by ≈ **1.34×**. Concretely, for the default parcel the app reports:

| | acres |
| --- | --- |
| Parcel (planar EPSG:3857) | 184.74 |
| Buildable (planar EPSG:3857, graded) | **148** (ceil of 147.47) |
| Buildable (equal-area cross-check, EPSG:3083 Texas Albers) | **109.71** |

So the graded figure overstates true ground acreage by ~34%. A standardized CRS
makes the autograder deterministic, which is a perfectly good reason to *mandate*
one — but for an actual buildable-land decision you'd measure in an equal-area or
State-Plane CRS. The app therefore **also computes and displays the equal-area
value** (in the "Method" panel and the API `meta`) so the honest number is never
hidden.

**Buffers are latitude-corrected.** Web Mercator also stretches *distances* by
`sec(latitude)` (~1.16× here). If I buffered a "30 m" wetland setback directly in
EPSG:3857 units it would be ~26 m on the ground. So buffer distances are divided
by `cos(latitude)` before buffering (a scalar, still no reprojection), keeping all
geometry ops and the area in one CRS while making the setbacks mean what they say.
This is a toggle (`latitude_correct_buffers`, default on) so the behavior is
explicit and reversible.

## Main tradeoffs

- **Backend as source of truth vs. instant feedback.** Re-analysis is a debounced
  server round-trip (~50 ms for one parcel) so the breakdown is always exact and
  consistent. The drawn-polygon area read-out is computed client-side for instant
  feedback while drawing; it uses the identical EPSG:3857 planar method.
- **Lean dependencies.** I store data as GeoJSON and use Shapely + pyproj only,
  avoiding the GDAL/Fiona/GeoPandas stack. Simpler install, fewer moving parts;
  the cost is no native read of large shapefiles/GeoPackages (the fetch script
  pulls GeoJSON from ArcGIS REST instead).
- **Custom draw tool vs. a library.** A ~150-line dependency-free polygon tool
  ([`frontend/src/lib/draw.ts`](frontend/src/lib/draw.ts)) gave full control over
  the carve/restore UX and avoided MapLibre/Mapbox-GL-Draw version friction.
- **Uniform inward yard setback** instead of true front/side/rear setbacks —
  good enough to demonstrate the mechanic, not a substitute for parsing a zoning
  code.

## Performance — and where it strains

- **Per-parcel analysis is bounded and fast.** Each constraint layer has an
  STRtree spatial index, so "which constraints touch this parcel?" is a
  bounding-box lookup, not a scan. Analysis then operates on a handful of
  geometries → ~50 ms for the demo parcel. This scales with constraints-per-parcel,
  not with total layer size.
- **Startup** loads every layer into memory and builds the indexes (~0.2 s for the
  sample). For a full county this grows linearly; the fix is to back the layers
  with PostGIS (or read on demand) instead of holding GeoJSON in RAM.
- **The real bottleneck as data grows is the map, not the math.** Serving and
  rendering thousands of parcels as raw GeoJSON gets heavy in the browser. The
  `/api/parcels` endpoint already supports a `bbox` filter and a `limit`; the
  production answer is vector tiles (e.g. `tippecanoe` → PMTiles) so the client
  only loads the current viewport. I tested the fetch path against the ~14k-parcel
  bbox; the analysis stays fast (it's per-parcel), but the all-parcels GeoJSON
  payload is where you'd switch to tiles.
- The committed flood GeoJSON (~2 MB) is dominated by a few very high-vertex
  polygons; geometry simplification for display (keeping full precision for
  analysis) would shrink it further.

## Where it breaks / what I'd do next

- **Invalid geometries:** real parcels/wetlands include self-intersections; I
  repair with `buffer(0)` on load. Pathological cases could still slip through.
- **No persistence / multi-user:** carve/restore edits live in the browser
  session. Next step: save scenarios server-side per parcel.
- **More constraints:** transmission-line easements and protected areas were on my
  list; HIFLD transmission and PAD-US are the sources. I left them out because the
  reachable endpoints didn't have line/area features in this AOI, but the engine
  takes any new layer with a buffer config without code changes.
- **True zoning setbacks** (front/side/rear by district) and **floodway vs. flood
  fringe** (hard-exclude the floodway, allow elevated build in the fringe) would
  make the regulatory model materially more accurate.
- **Units:** the UI buffers are in metres; US practitioners think in feet — a
  unit toggle would help.
