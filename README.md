# Weather Ingestion API

Extrai dados da [OpenWeather](https://openweathermap.org/api), guarda em PostgreSQL e expõe uma API REST documentada para consultá-los.

- **Extração:** clima atual, previsão de 5 dias (passos de 3 h) e qualidade do ar, com chave de API e parâmetros dinâmicos (coordenadas, idioma, unidades). Os 8 endpoints do plano gratuito são usados, incluindo os 3 de geocodificação.
- **Armazenamento:** PostgreSQL com tabelas tipadas, restrições de integridade e escrita idempotente: rodar a ingestão de novo não duplica nada.
- **Acesso remoto:** API REST em FastAPI com Swagger em `/docs`, ReDoc em `/redoc` e coleção do Postman em [`docs/postman_collection.json`](docs/postman_collection.json).
- **Docker:** banco, migração, API e um _worker_ de ingestão periódica sobem com um comando.

## Como rodar

Pré-requisito: Docker com Compose v2.

```bash
cp .env.example .env
# coloque sua chave em OPENWEATHER_API_KEY (opcional, veja abaixo)
docker compose up -d --build --wait
```

| O quê                    | Onde                                                    |
| ------------------------ | ------------------------------------------------------- |
| Swagger (testar na hora) | http://localhost:8000/docs                              |
| ReDoc                    | http://localhost:8000/redoc                             |
| OpenAPI                  | http://localhost:8000/openapi.json                      |
| Saúde                    | http://localhost:8000/health/ready                      |
| PostgreSQL               | `localhost:5432`, usuário/senha/banco `weather`         |

O `docker compose` sobe quatro serviços: `db` (PostgreSQL 17), `migrate` (aplica as migrações e termina), `api` (porta 8000) e `worker` (busca os dados de todas as cidades a cada 10 minutos).

**Sem chave, funciona igual.** Se `OPENWEATHER_API_KEY` estiver vazia, a aplicação responde com dados simulados **no mesmo formato da API real** (o simulador troca só a camada de transporte HTTP; validação, mapeamento e gravação são os mesmos). O `GET /health/ready` mostra qual modo está ativo (`openweather_mode`: `live` ou `fake`). Chaves novas da OpenWeather levam até 2 horas para ativar.

### Primeiros passos

```bash
# cadastrar uma cidade (já busca clima, previsão e qualidade do ar)
curl -X POST localhost:8000/api/v1/locations \
  -H 'content-type: application/json' -d '{"city": "São Paulo,BR"}'

# também por coordenadas ou CEP
curl -X POST localhost:8000/api/v1/locations -H 'content-type: application/json' \
  -d '{"latitude": -22.9068, "longitude": -43.1729}'
curl -X POST localhost:8000/api/v1/locations -H 'content-type: application/json' \
  -d '{"zip_code": "E14", "country": "GB"}'

# consultar
curl localhost:8000/api/v1/locations/1/weather/latest
curl "localhost:8000/api/v1/locations/1/weather?limit=50"
curl localhost:8000/api/v1/locations/1/weather/daily
curl localhost:8000/api/v1/locations/1/forecast
curl localhost:8000/api/v1/locations/1/air-quality/latest

# importar o histórico horário de qualidade do ar dos últimos 7 dias
curl -X POST localhost:8000/api/v1/locations/1/air-quality/backfill \
  -H 'content-type: application/json' -d '{"days": 7}'

# rodar uma ingestão agora e ver o relatório
curl -X POST localhost:8000/api/v1/ingestions
curl localhost:8000/api/v1/ingestions
```

Pela linha de comando, dentro do contêiner:

```bash
docker compose exec api weather-api add-location --city "Recife,BR"
docker compose exec api weather-api ingest
docker compose exec api weather-api check-openweather   # chama os 8 endpoints e valida o contrato
```

## Endpoints

Todos sob `/api/v1`. Datas em ISO 8601 **com fuso** (`Z` ou `-03:00`); intervalos são `[start, end)`.

| Método e rota                                      | O que faz                                                                     |
| -------------------------------------------------- | ----------------------------------------------------------------------------- |
| `POST /locations`                                  | Cadastra por `city`, `latitude`+`longitude` ou `zip_code`+`country` (201; 200 se já existia) |
| `GET /locations`                                   | Lista paginada (`limit`, `offset`)                                            |
| `GET /locations/{id}`                              | Detalhe                                                                       |
| `DELETE /locations/{id}`                           | Remove a cidade e todo o histórico dela                                        |
| `GET /locations/{id}/weather`                      | Histórico de observações, mais recente primeiro (`start`, `end`, `limit`, `cursor`) |
| `GET /locations/{id}/weather/latest`               | Última observação                                                             |
| `GET /locations/{id}/weather/daily`                | Resumo por dia **no fuso da cidade**: mín., máx., média, umidade, chuva, condição predominante |
| `GET /locations/{id}/forecast`                     | Previsão de 5 dias, a mais recente para cada horário                          |
| `GET /locations/{id}/air-quality`                  | Histórico de qualidade do ar (paginado)                                       |
| `GET /locations/{id}/air-quality/latest`           | Última medição                                                                |
| `GET /locations/{id}/air-quality/forecast`         | Previsão horária de 4 dias, consultada na hora (não armazenada)               |
| `POST /locations/{id}/air-quality/backfill`        | Importa o histórico horário de 1 a 30 dias                                    |
| `POST /ingestions`                                 | Roda uma ingestão (todas ou algumas cidades; uma ou mais fontes)              |
| `GET /ingestions`, `GET /ingestions/{id}`          | Relatório das execuções: inseridos, atualizados, sem mudança, falhas          |
| `GET /geocoding/direct`, `/reverse`, `/zip`        | Geocodificação da OpenWeather, sem gravar                                     |
| `GET /health/live`, `GET /health/ready`            | Processo de pé; banco acessível                                               |

**Erros** seguem o formato _problem details_ ([RFC 9457](https://www.rfc-editor.org/rfc/rfc9457)) com `code` estável e `request_id`:

```json
{
  "type": "about:blank",
  "title": "Recurso não encontrado",
  "status": 404,
  "code": "location_not_found",
  "detail": "Localização 999 não existe",
  "instance": "/api/v1/locations/999",
  "request_id": "1781745f07984d138f0d540233180ba9"
}
```

| Situação                                    | Resposta                                       |
| ------------------------------------------- | ---------------------------------------------- |
| Dado inválido                               | 422 `validation_error`, com a lista de campos  |
| Cidade, CEP ou coordenada não encontrados   | 404 `place_not_found`                          |
| Chave da OpenWeather recusada               | 502 `openweather_auth`                         |
| Limite da OpenWeather atingido              | 503 `openweather_rate_limited` + `Retry-After` |
| OpenWeather fora do ar ou lenta             | 502 `openweather_unavailable` + `Retry-After`  |
| Banco fora do ar                            | 503 `database_unavailable` + `Retry-After`     |
| Ingestão já em andamento                    | 409 `ingestion_in_progress`                    |

**Proteção das rotas de escrita:** com `ADMIN_TOKEN` definido, `POST` e `DELETE` exigem `Authorization: Bearer <token>`. As leituras continuam abertas. Sem `ADMIN_TOKEN` (o padrão, para facilitar a avaliação), nada é exigido.

## Banco de dados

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

O enunciado pede uma tabela; usei cinco porque cada fonte tem granularidade e regra de escrita diferentes (detalhes em [`docs/DECISOES.md`](docs/DECISOES.md)). O esquema é criado por **migração versionada** (Alembic), não pelo ORM na subida, e um teste garante que migração e modelos não divergem.

## Decisões principais

- **Escrita idempotente pela chave natural.** A OpenWeather atualiza o clima atual a cada ~10 minutos e repete o mesmo `dt` nesse intervalo. A unicidade `(location_id, observed_at)` com `ON CONFLICT DO NOTHING` torna seguro rodar a ingestão quantas vezes for: duas chamadas no mesmo intervalo gravam uma linha só. A previsão usa `ON CONFLICT DO UPDATE`, porque o valor previsto para um mesmo horário muda a cada rodada.
- **Colunas tipadas e o JSON original.** As métricas viram colunas com tipo e restrições (umidade 0–100, AQI 1–5), boas para consultar e agregar. O JSON recebido fica em `raw` (JSONB), porque o plano gratuito **não devolve o clima passado**: se amanhã eu precisar de um campo que não mapeei, só o `raw` permite reprocessar o que já foi coletado.
- **Cliente HTTP resiliente e educado.** _Retry_ só para falhas transitórias (timeout, 429 e 5xx), com _backoff_ exponencial com _jitter_, respeitando `Retry-After`. 401, 404 e resposta fora do contrato não são repetidos. Um _token bucket_ segura as chamadas abaixo do limite gratuito (60/min).
- **A chave nunca vai para o log.** A OpenWeather exige a chave na _query string_, e o `httpx` registra a URL completa em nível INFO; por isso o logger dele fica em WARNING, e há um teste que falha se a chave aparecer na saída.
- **Ingestão com trava distribuída e falha parcial.** Um _advisory lock_ do PostgreSQL impede duas ingestões ao mesmo tempo (API e worker, ou várias réplicas). Cada cidade e fonte é independente: se a previsão de uma cidade falha, o resto é gravado e a execução fica `partial`, com o erro registrado.
- **Worker separado da API.** O agendamento roda em outro processo (`weather-api worker`), com parada limpa no `SIGTERM`. A API não carrega tarefa de fundo, escala sem duplicar o agendador e reinicia sem perder ciclo.
- **Resumo diário no fuso da cidade.** "Que dia é" depende de onde se está: uma leitura às 02:30 UTC é dia anterior em São Paulo. O agrupamento usa o deslocamento de fuso que a própria OpenWeather devolve.
- **Paginação por cursor nas séries temporais.** Estável mesmo com inserções novas chegando, e com custo constante por página, ao contrário de `OFFSET`.

As alternativas descartadas, o custo de cada escolha e o que mudaria em outra escala estão em [`docs/DECISOES.md`](docs/DECISOES.md). A arquitetura, com diagramas, está em [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md), e o mapa da OpenWeather (endpoints, formatos, peculiaridades) em [`docs/OPENWEATHER.md`](docs/OPENWEATHER.md).

## Desenvolvimento e testes

Com [uv](https://docs.astral.sh/uv/) e Docker:

```bash
uv sync
make test        # sobe o Postgres do compose e roda a suíte
make check       # ruff, mypy estrito e testes (o mesmo que o CI)
```

| Comando                  | O que faz                                                         |
| ------------------------ | ----------------------------------------------------------------- |
| `make up` / `make down`  | Sobe ou para o ambiente                                           |
| `make logs`              | Logs da API e do worker (JSON, um evento por linha)               |
| `make check-openweather` | Chama os 8 endpoints reais e valida as respostas contra o contrato |
| `make record-fixtures`   | Grava as respostas reais como fixtures dos testes                 |
| `make api-docs`          | Regera `docs/openapi.json` e a coleção do Postman                 |

São 120 testes: unitários (cliente, _retry_, limite de taxa, contrato, simulador, mapeamento, paginação) e de integração contra **PostgreSQL de verdade** (migrações, idempotência, falha parcial, concorrência, fuso, erros HTTP, banco fora do ar). O CI no GitHub Actions roda lint, tipos, testes com Postgres e um teste de ponta a ponta com `docker compose up`.

## Configuração

| Variável                     | Padrão     | Para quê                                                    |
| ---------------------------- | ---------- | ----------------------------------------------------------- |
| `OPENWEATHER_API_KEY`        | vazio      | Chave da OpenWeather; vazia ativa o modo simulado           |
| `OPENWEATHER_MODE`           | `auto`     | `auto`, `live` (exige chave) ou `fake`                       |
| `OPENWEATHER_LANG`           | `pt_br`    | Idioma das descrições                                       |
| `INGESTION_INTERVAL_SECONDS` | `600`      | Intervalo do worker (mínimo 60)                              |
| `ADMIN_TOKEN`                | vazio      | Se definido, protege `POST` e `DELETE`                       |
| `POSTGRES_*`, `API_PORT`     | `weather`, `5432`, `8000` | Banco e portas                               |
| `LOG_LEVEL`, `LOG_FORMAT`    | `INFO`, `json` | Logs estruturados (`text` para ler no terminal)          |

## Limitações assumidas

- **A previsão guarda só o valor mais recente para cada horário.** Não dá para medir quanto a previsão errou ao longo do tempo; para isso seria preciso versionar por rodada (veja `docs/DECISOES.md`).
- **O fuso usado no resumo diário é o deslocamento atual da cidade.** Em lugares com horário de verão, dias da outra estação ficam deslocados em 1 hora. O Brasil não tem horário de verão hoje; a correção seria guardar o fuso IANA.
- **Chuva no resumo diário é o maior valor de `rain.1h`**, e não uma soma: `rain.1h` é o acumulado da última hora, e somar leituras a cada 10 minutos contaria a mesma chuva várias vezes.
- **Sem autenticação de usuários.** O `ADMIN_TOKEN` protege a cota da OpenWeather contra escrita anônima; não é controle de acesso por usuário.
- **As fixtures de previsão e geocodificação seguem o formato documentado.** A documentação da OpenWeather não mostra esses exemplos; `make record-fixtures` troca todas pelas respostas reais quando houver chave.

## O que faria com mais tempo

1. Versionar a previsão por rodada, para medir o erro de previsão por horizonte.
2. Guardar o fuso IANA (a partir das coordenadas) em vez do deslocamento.
3. Métricas Prometheus (latência e erros por endpoint da OpenWeather, duração da ingestão) e alertas.
4. Particionar as séries por mês quando o volume justificar (gatilhos em `docs/DECISOES.md`).
5. Publicar a imagem no GitHub Container Registry pelo CI.
