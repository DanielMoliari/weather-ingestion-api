# Arquitetura

## Contêineres

```mermaid
flowchart LR
    navegador([Navegador]) -->|HTTP :8080| web
    cliente([Cliente / Swagger / Postman]) -->|HTTP :8000| api
    subgraph compose[docker compose]
        web[web<br/>Nginx: painel React + proxy /api] --> api
        migrate[migrate<br/>alembic upgrade head] --> db[(PostgreSQL 17)]
        api[api<br/>FastAPI + uvicorn] --> db
        worker[worker<br/>ingestão a cada 10 min] --> db
    end
    api -->|HTTPS| ow[OpenWeather]
    worker -->|HTTPS| ow
```

`migrate` roda uma vez e termina. `api` e `worker` só sobem depois que ele termina com sucesso e o banco está saudável; usam a mesma imagem e o mesmo código, e muda só o comando. O _healthcheck_ da API consulta o banco (`/health/ready`), então "saudável" quer dizer "pronta para atender". O `web` só sobe com a API saudável: o Nginx entrega o build do painel e repassa `/api`, `/health`, `/docs`, `/redoc` e `/openapi.json` para a API, na mesma origem.

## Camadas

```mermaid
flowchart TB
    subgraph http[HTTP]
        routers[routers<br/>validação de entrada e formato de saída]
        problems[problems<br/>exceção → problem details]
        middleware[middleware<br/>request id e log de acesso]
    end
    subgraph dominio[Serviços]
        locations[LocationService]
        readings[ReadingsService]
        ingestion[IngestionService<br/>trava, concorrência, relatório]
    end
    subgraph dados[Dados]
        repos[repositórios<br/>SQL com SQLAlchemy]
        models[modelos e migrações]
    end
    subgraph externo[OpenWeather]
        client[OpenWeatherClient<br/>retry, limite, contrato]
        transport{{transporte HTTP<br/>real ou simulado}}
    end
    routers --> locations & readings & ingestion
    locations & readings & ingestion --> repos
    locations & readings & ingestion --> client
    client --> transport
    repos --> models
```

As rotas só validam, chamam um serviço e convertem para o modelo de resposta; nenhuma tem SQL ou regra. Os serviços abrem a transação e decidem o que é erro de negócio (`LocationNotFoundError`, `IngestionInProgressError`, `InvalidRangeError`), e `http/problems.py` é o único lugar que traduz essas exceções, e as da OpenWeather, em HTTP. O SQL fica nos repositórios, e as escritas usam `INSERT ... ON CONFLICT` do PostgreSQL.

`container.py` monta tudo uma vez por processo (motor do banco, cliente HTTP, serviços). Os testes trocam peças passando outro transporte HTTP ou outro motor, sem _monkeypatch_. A única diferença entre o modo real e o simulado é o transporte do `httpx`: URL, parâmetros, contrato, _retry_, limite de taxa e gravação são o mesmo código.

## Modelo de dados

```mermaid
erDiagram
    locations ||--o{ weather_observations : tem
    locations ||--o{ forecast_entries : tem
    locations ||--o{ air_quality_readings : tem
    locations {
        bigint id PK
        text name
        text country
        float latitude "único com longitude"
        float longitude
        int timezone_offset_seconds
    }
    weather_observations {
        bigint id PK
        bigint location_id FK
        timestamptz observed_at "único por cidade"
        float temperature_c
        smallint humidity_pct
        jsonb raw
    }
    forecast_entries {
        bigint id PK
        bigint location_id FK
        timestamptz forecast_for "único por cidade"
        float precipitation_probability
        jsonb raw
    }
    air_quality_readings {
        bigint id PK
        bigint location_id FK
        timestamptz observed_at "único por cidade"
        smallint aqi "1 a 5"
        float pm2_5
        jsonb raw
    }
    ingestion_runs {
        bigint id PK
        text trigger
        text status
        jsonb stats
        jsonb errors
    }
```

O enunciado pede uma tabela e usei cinco, porque cada fonte tem granularidade e regra de escrita próprias (a justificativa está em [`DECISOES.md`](DECISOES.md)). O diagrama mostra só as colunas principais. O esquema vem de migração versionada (Alembic), não do ORM na subida, e um teste garante que migração e modelos não divergem.

## Uma ingestão de ponta a ponta

```mermaid
sequenceDiagram
    participant W as worker ou POST /ingestions
    participant S as IngestionService
    participant PG as PostgreSQL
    participant OW as OpenWeather
    W->>S: run(trigger)
    S->>PG: pg_try_advisory_lock
    alt outra ingestão rodando
        PG-->>S: false
        S-->>W: IngestionInProgressError (409 / pula o ciclo)
    end
    S->>PG: fecha execuções órfãs, lê cidades, cria ingestion_run (running)
    par até 4 cidades em paralelo
        S->>OW: /data/2.5/weather (token bucket, retry)
        S->>PG: INSERT observação ON CONFLICT DO NOTHING; atualiza fuso
        S->>OW: /data/2.5/forecast
        S->>PG: INSERT 40 pontos ON CONFLICT DO UPDATE
        S->>OW: /data/2.5/air_pollution
        S->>PG: INSERT ON CONFLICT DO NOTHING
    end
    Note over S: erro numa fonte vira item do relatório, não aborta
    S->>PG: ingestion_run = succeeded / partial / failed + estatísticas
    S->>PG: pg_advisory_unlock
    S-->>W: relatório
```

Cada fonte de cada cidade grava na sua própria transação. Uma falha no meio não desfaz o que outras cidades já gravaram, e a próxima rodada completa o que faltou sem duplicar.

## Painel

A tela faz 4 requisições: saúde, `GET /overview` (a lista lateral inteira numa consulta, sem uma requisição por cidade), previsão e resumo diário. O gráfico (EvilCharts sobre Recharts) é carregado sob demanda, então a primeira pintura leva ~100 KB de JavaScript comprimido. Ícones Lucide e Meteocons (MIT) ficam guardados no projeto, sem CDN.

## Estrutura do código

```text
src/weather_api/
├── app.py, main.py          criação do FastAPI e ponto de entrada do uvicorn
├── cli.py                   worker, ingest, add-location, check-openweather
├── config.py                configuração por variáveis de ambiente (pydantic-settings)
├── container.py             composição das dependências
├── errors.py                erros de domínio, cada um com um code estável
├── logging.py               logs em JSON com request_id
├── db/                      motor, sessão e modelos
├── openweather/             cliente, contrato (schemas), erros, limite de taxa, simulador
├── locations/               cadastro (cidade, coordenadas, CEP)
├── readings/                consultas: histórico, resumo diário, previsão, ar
├── ingestion/               serviço de ingestão, mapeamento e relatório
└── http/                    erros HTTP, middleware, paginação, saúde, geocodificação
migrations/                  Alembic
web/                         painel: React + Vite, servido por Nginx (Dockerfile e nginx.conf próprios)
├── src/api/                 cliente tipado; schema.d.ts é gerado do OpenAPI
├── src/components/          cartões, lista, gráfico e formulário
└── src/lib/                 formatação (fuso, unidades, faixas de poluentes) e testes
deploy/nginx.conf            vhost do Nginx da VPS (HTTPS, limite de escrita)
tests/unit/                  sem banco e sem rede
tests/integration/           contra PostgreSQL real
tests/fixtures/samples/      exemplos da documentação (valores fixos)
tests/fixtures/openweather/  respostas para o teste de contrato (regraváveis)
```

## CI

```mermaid
flowchart LR
    push[push / PR] --> q[Lint e tipos<br/>ruff, ruff format, mypy --strict]
    push --> t[Testes<br/>pytest + PostgreSQL 17 como service]
    push --> w[Painel<br/>tipos gerados = OpenAPI, oxlint,<br/>vitest, build]
    push --> d[Docker<br/>compose up --wait, cadastro, leitura,<br/>check-openweather, painel pelo Nginx]
```

Os quatro jobs rodam em paralelo. O de Docker garante que o "sobe com um comando" continue verdadeiro a cada mudança.
