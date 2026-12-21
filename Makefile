.DEFAULT_GOAL := help
COMPOSE := docker compose

.PHONY: help up down logs reset install lint format typecheck test check check-openweather record-fixtures api-docs web-dev web-check

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

up: ## Sobe banco, migração, API, worker e painel
	$(COMPOSE) up -d --build --wait

down: ## Para tudo (mantém os dados)
	$(COMPOSE) down

reset: ## Para tudo e apaga o volume do banco
	$(COMPOSE) down -v

logs: ## Acompanha os logs da API, do worker e do Nginx
	$(COMPOSE) logs -f api worker web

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

api-docs: ## Regera docs/openapi.json, a coleção do Postman e os tipos do painel
	uv run python scripts/export_api_docs.py
	cd web && npm run gen:api

web-dev: ## Painel em modo de desenvolvimento (http://localhost:5173, usa a API da porta 8000)
	cd web && npm install && npm run dev

web-check: ## Tipos, lint, testes e build do painel
	cd web && npm ci && npm run typecheck && npm run lint && npm test && npm run build
