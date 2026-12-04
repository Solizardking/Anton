.PHONY: install dev backend frontend test build typecheck check docker
PY ?= .venv/bin/python

install:            ## Python venv + package (with server/dev extras) + frontend deps
	test -x $(PY) || python3 -m venv .venv
	$(PY) -m pip --version >/dev/null 2>&1 || $(PY) -m ensurepip -q
	$(PY) -m pip install -q -e ".[dev]"
	cd frontend && npm ci

dev:                ## backend :8000 + frontend :5173 (mock mode unless ARISTOTLE_MODE=live)
	./scripts/dev.sh

backend:
	ARISTOTLE_MODE=$${ARISTOTLE_MODE:-mock} $(PY) -m uvicorn aristotle_api.main:create_app --factory --reload --port 8000

frontend:
	cd frontend && npx vite

test:
	$(PY) -m pytest -q

typecheck:
	cd frontend && npm run typecheck

build:
	cd frontend && npm run build

check: test typecheck build

docker:
	docker compose up --build
