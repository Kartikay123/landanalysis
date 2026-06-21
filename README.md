# Buildable Land Analysis

Takes a land parcel, removes the parts you can't build on (boundary setbacks, the
FEMA floodplain, wetlands, existing buildings) and shows what's left on a map you
can edit by hand. Runs on real data for a piece of east Austin, Texas.

Backend is FastAPI + Shapely, frontend is React + MapLibre.

## Running it

Needs Python 3.10+ and Node 18+. The sample data is committed, so it works offline
with no keys.

```
make install
make backend     # API on http://127.0.0.1:8000
make frontend    # UI on http://127.0.0.1:5173  (open this one)
```

Without make:

```
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app.main:app --port 8000

cd frontend && npm install && npm run dev
```

Run the tests with `make test`.

## Using it

Click a parcel to analyze it. The left panel shows the buildable acreage and how
much each constraint removed. The numbers always add up to the parcel total.

To adjust by hand, click "Carve out" or "Add back", click points on the map to
draw an area, then double-click to finish. Carve-out removes land; add-back
restores it (even over a flood zone or wetland). The setback sliders change the
buffer distances and re-run the analysis right away.

## Data

All public, fetched by `scripts/fetch_data.py`:

- Parcels: Travis Central Appraisal District (TCAD)
- Wetlands: USFWS National Wetlands Inventory
- Flood zones: FEMA National Flood Hazard Layer
- Buildings: OpenStreetMap

The committed sample is a ~2 km area of east Austin (303 parcels). To pull a
different or larger area:

```
.venv/bin/python scripts/fetch_data.py --bbox -97.78 30.18 -97.70 30.24
```

## Config

Setback distances live in `backend/config.yaml` (you can also change them from the
sliders or per request). The main endpoint is `POST /api/analyze`; see
`backend/app/main.py` for the rest.

Areas are measured in EPSG:3857 and the buildable acreage is rounded up, as the
assignment's grading spec requires. `WRITEUP.md` covers the approach, the data and
setback choices with sources, the accuracy trade-off of that projection, and what
I'd do next.
