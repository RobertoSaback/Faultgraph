.PHONY: scan-secrets scan-staged audit setup dev api worker web api-types e2e migrate index index-dense eval eval-agent eval-security eval-holdout lint typecheck test check build up down demo-up demo-down demo-deploy terraform-check aws-plan aws-apply aws-outputs aws-smoke aws-leftovers aws-destroy

setup: ## Install Python (with local models) and frontend dependencies
	uv sync --extra models
	pnpm --dir apps/web install --frozen-lockfile

index: ## Build a lexical-only index bundle (no models needed)
	uv run faultgraph index

index-dense: ## Build the index bundle with dense vectors
	uv run faultgraph index --dense

eval: index-dense ## Run the retrieval ablation on the development set
	uv run faultgraph eval-retrieval

# The model the investigator evaluations use: ollama (local, free) or anthropic (paid; needs
# FAULTGRAPH_ANTHROPIC_API_KEY and FAULTGRAPH_LLM_MODEL=claude-haiku-5-5).
EVAL_LLM ?= ollama

eval-agent: index-dense ## Run the investigator on the development cases (EVAL_LLM=ollama or anthropic)
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=$(EVAL_LLM) uv run faultgraph eval-agent

eval-security: index-dense ## Run the prompt-injection and disclosure cases
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=$(EVAL_LLM) uv run faultgraph eval-agent --dataset evals/datasets/investigations-security-v1

eval-holdout: index-dense ## Measure on the holdout sets. Never tune anything on these results
	FAULTGRAPH_LOCAL_MODELS=true uv run faultgraph eval-retrieval --dataset evals/datasets/retrieval-holdout-v1
	FAULTGRAPH_LOCAL_MODELS=true FAULTGRAPH_LLM_PROVIDER=$(EVAL_LLM) uv run faultgraph eval-agent --dataset evals/datasets/investigations-holdout-v1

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

check: lint typecheck test ## Everything CI runs, except the builds and the security job

GITLEAKS = ghcr.io/gitleaks/gitleaks:v8.28.0@sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854

scan-secrets: ## Scan the whole Git history for secrets (Docker; nothing leaves the machine)
	docker run --rm -v "$(CURDIR):/repo:ro" $(GITLEAKS) git /repo --config /repo/.gitleaks.toml --redact --no-banner

scan-staged: ## Scan only what is staged; suitable as a pre-commit hook (see SECURITY.md)
	docker run --rm -v "$(CURDIR):/repo:ro" $(GITLEAKS) git /repo --pre-commit --staged --config /repo/.gitleaks.toml --redact --no-banner

audit: ## Known vulnerabilities in the locked Python and frontend dependencies
	@mkdir -p var
	uv export --frozen --all-extras --no-hashes --no-emit-project > var/requirements-audit.txt
	uvx pip-audit==2.10.1 -r var/requirements-audit.txt --no-deps --disable-pip --progress-spinner off
	pnpm --dir apps/web audit --prod

build: ## Build the production images
	docker compose build

up: ## Start the stack with Docker Compose
	docker compose up -d --wait

down:
	docker compose down

DEMO = FAULTGRAPH_DOMAIN=localhost FAULTGRAPH_HTTP_PORT=8080 FAULTGRAPH_HTTPS_PORT=8443 docker compose -f deploy/compose.demo.yml

demo-up: ## Run the public-demo stack locally at https://localhost:8443 (Caddy's own certificate)
	$(DEMO) up -d --build --wait

demo-down: ## Stop the local public-demo stack and delete its data
	$(DEMO) down -v

demo-deploy: ## Send HEAD to the demo host, build and restart: make demo-deploy HOST=deploy@1.2.3.4 DOMAIN=demo.example.com
	@test -n "$(HOST)" -a -n "$(DOMAIN)" || (echo "usage: make demo-deploy HOST=user@host DOMAIN=name" && exit 2)
	scripts/deploy-demo.sh $(HOST) $(DOMAIN)

# Real AWS lab (M8). Nothing below runs in CI or in `make check`, except terraform-check.
# Every target that reaches AWS needs credentials of the dedicated lab account, and
# aws-apply and aws-destroy refuse to run without an explicit CONFIRM.

TF ?= $(shell command -v terraform 2>/dev/null || echo $(CURDIR)/.tools/terraform)
LAB = infra/terraform/environments/lab
LAB_ARGS = $(if $(AWS_PROFILE),--profile $(AWS_PROFILE),)

terraform-check: ## Format and validate the Terraform. Needs no credentials and calls no AWS API
	$(TF) fmt -check -recursive infra/terraform
	$(TF) -chdir=$(LAB) init -backend=false -input=false >/dev/null
	$(TF) -chdir=$(LAB) validate

aws-plan: ## Write a plan for the lab to var/lab.tfplan and show it. Creates nothing
	@mkdir -p var
	$(TF) -chdir=$(LAB) init -input=false >/dev/null
	$(TF) -chdir=$(LAB) plan -input=false -out=$(CURDIR)/var/lab.tfplan

aws-apply: ## Apply the saved plan. Creates billable resources: CONFIRM=apply
	@test "$(CONFIRM)" = "apply" || { echo "This creates resources in AWS. Read the plan, then: make aws-apply CONFIRM=apply"; exit 1; }
	$(TF) -chdir=$(LAB) apply -input=false $(CURDIR)/var/lab.tfplan
	$(MAKE) aws-outputs

aws-outputs: ## Save what was deployed to var/lab-outputs.json (never committed)
	@mkdir -p var
	$(TF) -chdir=$(LAB) output -json > var/lab-outputs.json

aws-smoke: ## Send a few synthetic orders to the lab: COUNT=20 INVALID=0
	uv run --extra aws faultgraph lab $(LAB_ARGS) smoke --count $(or $(COUNT),20) --invalid $(or $(INVALID),0)

aws-leftovers: ## List what still carries the project tag in the lab account
	uv run --extra aws faultgraph lab $(LAB_ARGS) leftovers

aws-destroy: ## Destroy the lab: CONFIRM=destroy
	@test "$(CONFIRM)" = "destroy" || { echo "This destroys the lab. Export the Replay first, then: make aws-destroy CONFIRM=destroy"; exit 1; }
	$(TF) -chdir=$(LAB) destroy -input=false
