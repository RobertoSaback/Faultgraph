.PHONY: setup dev api worker web api-types e2e migrate index index-dense eval eval-agent eval-security eval-holdout lint typecheck test check build up down

setup: ## Install Python (with local models) and frontend dependencies
	uv sync --extra models
	pnpm --dir apps/web install --frozen-lockfile

index: ## Build a lexical-only index bundle (no models needed)
	uv run faultgraph index

index-dense: ## Build the index bundle with dense vectors
	uv run faultgraph index --dense

eval: index-dense ## Run the retrieval ablation on the development set
	uv run faultgraph eval-retrieval

eval-agent: index-dense ## Run the investigator on the development cases with the local Ollama model
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=ollama uv run faultgraph eval-agent

eval-security: index-dense ## Run the prompt-injection and disclosure cases
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=ollama uv run faultgraph eval-agent --dataset evals/datasets/investigations-security-v1

eval-holdout: index-dense ## Measure on the holdout sets. Never tune anything on these results
	FAULTGRAPH_LOCAL_MODELS=true uv run faultgraph eval-retrieval --dataset evals/datasets/retrieval-holdout-v1
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=ollama uv run faultgraph eval-agent --dataset evals/datasets/investigations-holdout-v1

dev: index-dense ## Build the index, then run the API, a worker and the frontend together
	$(MAKE) -j3 api worker web

api:
	FAULTGRAPH_LOCAL_MODELS=true uv run faultgraph serve --reload

worker: ## Run queued investigations. Set FAULTGRAPH_LLM_PROVIDER=ollama to use a local model
	FAULTGRAPH_LOCAL_MODELS=true uv run faultgraph worker

web:
	pnpm --dir apps/web dev

api-types: ## Regenerate the frontend's types from the API's OpenAPI schema
	uv run faultgraph openapi > apps/web/lib/openapi.json
	pnpm --dir apps/web api-types

e2e: ## Browser tests against a running stack (make dev or make up); needs Chrome installed
	pnpm --dir apps/web e2e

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
	pnpm --dir apps/web test

check: lint typecheck test ## Everything CI runs, except the builds

build: ## Build the production images
	docker compose build

up: ## Start the stack with Docker Compose
	docker compose up -d --wait

down:
	docker compose down
