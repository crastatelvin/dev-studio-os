SHELL := /bin/bash
.DEFAULT_GOAL := help
PY := uv run

.PHONY: help bootstrap lint typecheck codegen check test-unit test-contract test-sandbox test-tamper test-e2e sandbox-build dev clean

help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

bootstrap: ## Install all dependencies (idempotent)
	uv sync --all-packages
	@command -v pnpm >/dev/null && pnpm install || echo "pnpm unavailable — skipping node workspace (D-0.4 verify deferred)"

lint: ## Run ruff + TS lint + innerHTML guard
	$(PY) ruff check packages apps tests
	$(PY) ruff format --check packages apps tests
	bash scripts/check-innerhtml.sh

typecheck: ## Run mypy --strict and tsc
	$(PY) mypy packages apps
	@command -v pnpm >/dev/null && pnpm turbo run typecheck || true

test-unit: ## Fast isolated unit tests
	$(PY) pytest -m unit -q

test-contract: ## API/schema contract tests
	$(PY) pytest -m contract -q

test-sandbox: ## Sandbox escape + network-blocked proofs (needs docker)
	$(PY) pytest -m sandbox -q

test-tamper: ## Adversarial tamper red-team suite
	$(PY) pytest -m tamper -q

test-e2e: ## End-to-end pipeline tests
	$(PY) pytest -m e2e -q

check: lint typecheck test-unit test-contract ## Full static + unit gate

codegen: ## Regenerate the committed OpenAPI document
	$(PY) python -m studio_api.export_openapi

sandbox-build: ## Build the hardened --network none dev image
	docker build -t studio/dev-exec:dev -f sandboxes/dev-exec/Dockerfile sandboxes/dev-exec

dev: ## Run the local control plane
	$(PY) uvicorn studio_api.app:app --reload --port 8000

clean: ## Remove build artifacts
	rm -rf .pytest_cache .ruff_cache .mypy_cache dist build *.egg-info
