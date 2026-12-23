.PHONY: install dev test check docker
PY ?= .venv/bin/python

install:   ## Python environment and web packages
	test -x $(PY) || python3 -m venv .venv
	$(PY) -m pip install -q -e ".[dev]"
	cd frontend && npm ci

dev:       ## API on :8000, web app on :5173
	./scripts/dev.sh

test:
	$(PY) -m pytest -q

check: test
	cd frontend && npm run build
	cd ergo && go vet ./... && go test ./...

docker:
	docker compose up --build
