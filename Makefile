# Convenience targets. See README.md for the full story.
.PHONY: install backend frontend build serve test fetch-data

# One-time setup: Python venv + backend deps + frontend deps.
install:
	python3 -m venv .venv
	.venv/bin/pip install -r backend/requirements.txt
	cd frontend && npm install

# Terminal 1: API on http://127.0.0.1:8000
backend:
	.venv/bin/uvicorn backend.app.main:app --reload --port 8000

# Terminal 2: dev UI on http://127.0.0.1:5173 (proxies /api to :8000)
frontend:
	cd frontend && npm run dev

# Single-process production mode: build UI, then open http://127.0.0.1:8000
build:
	cd frontend && npm run build
serve: build
	.venv/bin/uvicorn backend.app.main:app --port 8000

test:
	.venv/bin/python -m pytest backend/tests -q

# Refresh the bundled sample (or pass ARGS="--bbox ..." for a different area).
fetch-data:
	.venv/bin/python scripts/fetch_data.py $(ARGS)
