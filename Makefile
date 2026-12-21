.DEFAULT_GOAL := help
COMPOSE := docker compose

.PHONY: help up down logs reset install lint format typecheck test check check-openweather record-fixtures api-docs

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

up: ## Sobe banco, migração, API e worker
	$(COMPOSE) up -d --build --wait

down: ## Para tudo (mantém os dados)
	$(COMPOSE) down

reset: ## Para tudo e apaga o volume do banco
	$(COMPOSE) down -v

logs: ## Acompanha os logs da API e do worker
	$(COMPOSE) logs -f api worker

install: ## Instala as dependências locais (uv)
	uv sync

lint: ## Ruff (lint e formatação)
	uv run ruff check .
	uv run ruff format --check .

format: ## Formata o código
	uv run ruff format .
	uv run ruff check --fix .

typecheck: ## mypy em modo estrito
	uv run mypy

test: ## Testes (sobe o Postgres se precisar)
	$(COMPOSE) up -d --wait db
	uv run pytest

check: lint typecheck test ## Tudo que o CI roda

check-openweather: ## Chama os 8 endpoints da OpenWeather e valida o contrato
	uv run weather-api check-openweather

record-fixtures: ## Grava as respostas reais da OpenWeather como fixtures dos testes
	uv run weather-api check-openweather --record

api-docs: ## Regera docs/openapi.json e a coleção do Postman
	uv run python scripts/export_api_docs.py
