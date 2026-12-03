.PHONY: setup dev api web migrate index lint typecheck test check build up down

setup: ## Install Python and frontend dependencies
	uv sync
	pnpm --dir apps/web install --frozen-lockfile

index: ## Build the index bundle from the enabled sources
	uv run faultgraph index

dev: index ## Build the index, then run the API and the frontend together
	$(MAKE) -j2 api web

api:
	uv run faultgraph serve --reload

web:
	pnpm --dir apps/web dev

migrate: ## Apply pending database migrations
	uv run faultgraph migrate

lint:
	uv run ruff format --check .
	uv run ruff check .
	pnpm --dir apps/web lint

typecheck:
	uv run mypy
	pnpm --dir apps/web typecheck

test:
	uv run pytest -q

check: lint typecheck test ## Everything CI runs, except the builds

build: ## Build the production images
	docker compose build

up: ## Start the stack with Docker Compose
	docker compose up -d --wait

down:
	docker compose down
