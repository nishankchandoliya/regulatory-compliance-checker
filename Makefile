PY = .venv/bin/python

# creates the venv and installs pinned packages
setup:
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt
	.venv/bin/pre-commit install

lint:
	.venv/bin/ruff check .

test:
	$(PY) -m pytest -q

#starts postgres + pgvector and waits until it is healthy
db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

.PHONY: setup lint test db-up db-down
