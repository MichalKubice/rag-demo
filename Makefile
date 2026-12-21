SHELL := /bin/bash
DOCKER ?= docker
TENANT ?= demo
EVAL_COMMAND ?= validate
export TENANT EVAL_COMMAND

.DEFAULT_GOAL := help
.PHONY: help demo index status eval check smoke

help:
	@echo 'make demo    - build and start the stack (no indexing)'
	@echo 'make index   - index a tenant (TENANT=demo); calls OpenAI and Pinecone'
	@echo 'make status  - show the active index generation'
	@echo 'make eval    - validate the evaluation dataset against the frozen corpus'
	@echo 'make check   - lint, type-check, build and test everything offline'
	@echo 'make smoke   - query a running, indexed stack'

demo:
	$(DOCKER) compose --env-file settings.example up --build --wait --wait-timeout 180

index:
	$(DOCKER) compose --env-file settings.example exec -T python rag-index index --tenant "$$TENANT"

status:
	$(DOCKER) compose --env-file settings.example exec -T python rag-index status --tenant "$$TENANT"

eval:
	$(DOCKER) compose --env-file settings.example exec -T python rag-eval "$$EVAL_COMMAND"

check:
	bash tools/check.sh

smoke:
	bash tools/smoke.sh
