PYTHON ?= python3.15
VENV := .venv/bin
TEST_DATABASE_URL ?= mariadb+asyncmy://test:test-password@127.0.0.1:3307/starter_test?charset=utf8mb4

.PHONY: venv install install-dev run lint format typecheck test test-integration migrate makemigration up down

venv:
	$(PYTHON) -m venv .venv

install:
	$(VENV)/python -m pip install -r requirements.txt

install-dev:
	$(VENV)/python -m pip install -r requirements-dev.txt

run:
	$(VENV)/uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8001 --no-access-log --no-proxy-headers

lint:
	$(VENV)/ruff check .
	$(VENV)/ruff format --check .

format:
	$(VENV)/ruff check --fix .
	$(VENV)/ruff format .

typecheck:
	$(VENV)/mypy app

test:
	$(VENV)/pytest tests/unit

test-integration: export TEST_DATABASE_URL := $(TEST_DATABASE_URL)
test-integration:
	$(VENV)/python -m scripts.check_test_database
	docker compose -f docker-compose.test.yml up -d --wait
	DATABASE_URL="$$TEST_DATABASE_URL" $(VENV)/alembic upgrade head
	PYTEST_ADDOPTS= $(VENV)/pytest tests --cov=app --cov-report=term-missing
	$(VENV)/python -m scripts.check_test_database
	DATABASE_URL="$$TEST_DATABASE_URL" $(VENV)/alembic downgrade base

migrate:
	$(VENV)/alembic upgrade head

makemigration:
	@test -n "$(m)" || (echo 'Usage: make makemigration m="description"' >&2; exit 1)
	$(VENV)/alembic revision --autogenerate -m "$(m)"

up:
	docker compose up -d --build --wait

down:
	docker compose down
