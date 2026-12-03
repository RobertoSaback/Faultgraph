.PHONY: setup dev api worker web migrate index index-dense eval eval-agent lint typecheck test check build up down

setup: ## Install Python (with local models) and frontend dependencies
	uv sync --extra models
	pnpm --dir apps/web install --frozen-lockfile

index: ## Build a lexical-only index bundle (no models needed)
	uv run faultgraph index

index-dense: ## Build the index bundle with dense vectors
	uv run faultgraph index --dense

eval: index-dense ## Run the retrieval ablation and write evals/results
	uv run faultgraph eval-retrieval

eval-agent: index-dense ## Run the investigator on fixed cases with the local Ollama model
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=ollama uv run faultgraph eval-agent

dev: index-dense ## Build the index, then run the API, a worker and the frontend together
	$(MAKE) -j3 api worker web

api:
	FAULTGRAPH_LOCAL_MODELS=true uv run faultgraph serve --reload

worker: ## Run queued investigations. Set FAULTGRAPH_LLM_PROVIDER=ollama to use a local model
	FAULTGRAPH_LOCAL_MODELS=true uv run faultgraph worker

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
