# Arquitetura

## Contêineres

```mermaid
flowchart LR
    cliente([Cliente / Swagger / Postman]) -->|HTTP :8000| api
    subgraph compose[docker compose]
        migrate[migrate<br/>alembic upgrade head] --> db[(PostgreSQL 17)]
        api[api<br/>FastAPI + uvicorn] --> db
        worker[worker<br/>ingestão a cada 10 min] --> db
    end
    api -->|HTTPS| ow[OpenWeather]
    worker -->|HTTPS| ow
```

- `migrate` roda uma vez e termina; `api` e `worker` só sobem depois que ele termina com sucesso e o banco está saudável.
- `api` e `worker` usam a mesma imagem e o mesmo código; muda só o comando.
- O _healthcheck_ da API consulta o banco (`/health/ready`), então "saudável" significa "pronta para atender".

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

- **Rotas finas:** validam, chamam um serviço e convertem para o modelo de resposta. Nenhuma tem SQL ou regra.
- **Serviços** abrem a transação e decidem o que é erro de negócio (`LocationNotFoundError`, `IngestionInProgressError`, `InvalidRangeError`). Uma função só (`http/problems.py`) traduz essas exceções e as da OpenWeather em HTTP.
- **Repositórios** concentram o SQL. As escritas usam `INSERT ... ON CONFLICT` do PostgreSQL.
- **`container.py`** monta tudo uma vez por processo (motor do banco, cliente HTTP, serviços). Os testes trocam peças passando outro transporte HTTP ou outro motor, sem _monkeypatch_.
- **Uma única diferença entre modo real e simulado:** o transporte do `httpx`. URL, parâmetros, validação do contrato, _retry_, limite de taxa e gravação são o mesmo código.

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

Cada fonte de cada cidade grava na **sua própria transação**: uma falha no meio não desfaz o que outras cidades já gravaram, e a próxima rodada completa o que faltou sem duplicar.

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
    push --> d[Docker<br/>compose up --wait, cadastro, leitura,<br/>check-openweather]
```

Os três jobs rodam em paralelo. O de Docker prova que o enunciado "sobe com um comando" continua verdadeiro a cada mudança.
