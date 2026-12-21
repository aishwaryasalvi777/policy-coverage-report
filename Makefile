.PHONY: install samples test lint serve dev build-web clean

install:
	uv sync

samples:
	uv run python scripts/fetch_samples.py
	uv run python scripts/make_samples.py

test:
	uv run pytest -q

lint:
	uv run ruff check backend scripts tests && uv run ruff format --check backend scripts tests

serve:
	uv run uvicorn policy_report.api:app --port 8000

dev:
	uv run uvicorn policy_report.api:app --port 8000 --reload & cd web && npm run dev

build-web:
	cd web && npm ci && npm run build

clean:
	rm -rf .pytest_cache .ruff_cache web/tsconfig.tsbuildinfo saved_ai/*.lock saved_ai/*.tmp
	find . -name __pycache__ -not -path "./.venv/*" -not -path "./web/node_modules/*" -prune -exec rm -rf {} +
