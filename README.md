# Weather Ingestion API

Busca clima atual, previsão de 5 dias (passos de 3 h) e qualidade do ar na [OpenWeather](https://openweathermap.org/api), grava em PostgreSQL e expõe tudo por uma API REST em FastAPI. Uso os 8 endpoints do plano gratuito, incluindo os 3 de geocodificação. Rodar a ingestão de novo não duplica dados.

Um worker coleta todas as cidades a cada 10 minutos. Acrescentei, fora do enunciado, um painel em React servido por Nginx para ver os dados sem abrir o Swagger. Swagger fica em `/docs`, ReDoc em `/redoc` e a coleção do Postman em [`docs/postman_collection.json`](docs/postman_collection.json).

Está no ar em **https://clima.72.60.150.215.nip.io** (painel, e a API em `/docs`).

## Como rodar

Pré-requisitos: Docker com Compose v2 e uma chave gratuita da OpenWeather (crie em https://home.openweathermap.org/api_keys; uma chave nova pode levar até 2 horas para ativar).

```bash
cp .env.example .env
# edite o .env e preencha OPENWEATHER_API_KEY
docker compose up -d --build --wait
```

| O quê      | Onde                                              |
| ---------- | ------------------------------------------------- |
| Painel     | http://localhost:8080                             |
| Swagger    | http://localhost:8000/docs                        |
| ReDoc      | http://localhost:8000/redoc                       |
| OpenAPI    | http://localhost:8000/openapi.json                |
| Saúde      | http://localhost:8000/health/ready                |
| PostgreSQL | `localhost:5432`, usuário/senha/banco `weather`   |

Sobem cinco serviços: `db` (PostgreSQL 17), `migrate` (aplica as migrações e termina), `api` (porta 8000), `worker` (ingestão a cada 10 minutos) e `web` (Nginx na porta 8080, com o painel e um proxy para a API).

Sem chave, a aplicação responde com dados simulados no mesmo formato da API real: troco só o transporte HTTP, então validação, mapeamento e gravação são o código de sempre. Uso isso nos testes e para rodar sem conta na OpenWeather. `GET /health/ready` mostra o modo ativo em `openweather_mode` (`live` ou `fake`).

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

Todos sob `/api/v1`. Datas em ISO 8601 com fuso (`Z` ou `-03:00`); intervalos são `[start, end)`.

| Método e rota                               | O que faz                                                                         |
| ------------------------------------------- | --------------------------------------------------------------------------------- |
| `POST /locations`                           | Cadastra por `city`, `latitude`+`longitude` ou `zip_code`+`country` (201; 200 se já existia) |
| `GET /locations`                            | Lista paginada (`limit`, `offset`)                                                |
| `GET /locations/{id}`                       | Detalhe                                                                           |
| `DELETE /locations/{id}`                    | Remove a cidade e o histórico dela                                                |
| `GET /locations/{id}/weather`               | Histórico, mais recente primeiro (`start`, `end`, `limit`, `cursor`)              |
| `GET /locations/{id}/weather/latest`        | Última observação                                                                 |
| `GET /locations/{id}/weather/daily`         | Resumo por dia no fuso da cidade: mín., máx., média, umidade, chuva, condição predominante |
| `GET /locations/{id}/forecast`              | Previsão de 5 dias, a mais recente para cada horário                              |
| `GET /locations/{id}/air-quality`           | Histórico de qualidade do ar (paginado)                                           |
| `GET /locations/{id}/air-quality/latest`    | Última medição                                                                    |
| `GET /locations/{id}/air-quality/forecast`  | Previsão horária de 4 dias, consultada na hora (não armazenada)                   |
| `POST /locations/{id}/air-quality/backfill` | Importa o histórico horário de 1 a 30 dias                                        |
| `GET /overview`                             | Todas as cidades com a última observação e a última qualidade do ar              |
| `POST /ingestions`                          | Roda uma ingestão (todas ou algumas cidades; uma ou mais fontes)                  |
| `GET /ingestions`, `GET /ingestions/{id}`   | Relatório das execuções: inseridos, atualizados, sem mudança, falhas              |
| `GET /geocoding/direct`, `/reverse`, `/zip` | Geocodificação da OpenWeather, sem gravar                                         |
| `GET /health/live`, `GET /health/ready`     | Processo de pé; banco acessível                                                   |

Os erros seguem _problem details_ ([RFC 9457](https://www.rfc-editor.org/rfc/rfc9457)), com `code` estável e `request_id`:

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

| Situação                                  | Resposta                                       |
| ----------------------------------------- | ---------------------------------------------- |
| Dado inválido                             | 422 `validation_error`, com a lista de campos  |
| Cidade, CEP ou coordenada não encontrados | 404 `place_not_found`                          |
| Chave da OpenWeather recusada             | 502 `openweather_auth`                         |
| Limite da OpenWeather atingido            | 503 `openweather_rate_limited` + `Retry-After` |
| OpenWeather fora do ar ou lenta           | 502 `openweather_unavailable` + `Retry-After`  |
| Banco fora do ar                          | 503 `database_unavailable` + `Retry-After`     |
| Ingestão já em andamento                  | 409 `ingestion_in_progress`                    |

Com `ADMIN_TOKEN` definido, `POST` e `DELETE` exigem `Authorization: Bearer <token>` e as leituras continuam abertas. Deixei vazio por padrão, para facilitar a avaliação.

## Painel

Em http://localhost:8080, para cada cidade cadastrada: o tempo agora (a cor do cartão segue o céu da cidade, calculada pelo nascer e pôr do sol que a OpenWeather devolve), a qualidade do ar com cada poluente na faixa da OpenWeather, a previsão de 5 dias, o resumo por dia e um campo para cadastrar cidade, mais o botão "Coletar agora", que chama `POST /ingestions`. É React com TypeScript (Vite), servido por Nginx. Os tipos do cliente são gerados do OpenAPI da API, e o CI quebra se os tipos commitados não baterem com ela. As escolhas estão em `docs/DECISOES.md`.

## Testes

Precisa de [uv](https://docs.astral.sh/uv/) e Docker:

```bash
uv sync
make test        # sobe o Postgres do compose e roda a suíte
make check       # ruff, mypy estrito e testes (o mesmo que o CI)
make web-check   # tipos, lint, testes e build do painel
```

São 121 testes na API e 27 no painel. Os da API são unitários (cliente, _retry_, limite de taxa, contrato, simulador, mapeamento, paginação) e de integração contra PostgreSQL de verdade (migrações, idempotência, falha parcial, concorrência, fuso, erros HTTP, banco fora do ar). O CI no GitHub Actions roda lint, tipos, testes com Postgres e um teste de ponta a ponta com `docker compose up`.

Outros alvos do `Makefile`: `make up`, `make down`, `make logs`, `make check-openweather` (chama os 8 endpoints reais e valida o contrato), `make record-fixtures` (grava as respostas reais como fixtures), `make api-docs` (regera `docs/openapi.json`, a coleção do Postman e os tipos do painel) e `make web-dev` (painel em http://localhost:5173).

## Configuração

| Variável                             | Padrão                            | Para quê                                          |
| ------------------------------------ | --------------------------------- | ------------------------------------------------- |
| `OPENWEATHER_API_KEY`                | vazio                             | Chave da OpenWeather; vazia ativa o modo simulado |
| `OPENWEATHER_MODE`                   | `auto`                            | `auto`, `live` (exige chave) ou `fake`            |
| `OPENWEATHER_LANG`                   | `pt_br`                           | Idioma das descrições                             |
| `INGESTION_INTERVAL_SECONDS`         | `600`                             | Intervalo do worker (mínimo 60)                   |
| `ADMIN_TOKEN`                        | vazio                             | Se definido, protege `POST` e `DELETE`            |
| `POSTGRES_*`, `API_PORT`, `WEB_PORT` | `weather`, `5432`, `8000`, `8080` | Banco e portas                                    |
| `LOG_LEVEL`, `LOG_FORMAT`            | `INFO`, `json`                    | Logs estruturados (`text` para ler no terminal)   |

## Em produção

Rodo numa VPS pequena (1 vCPU, 4 GB) que já hospeda outros sites, então o projeto entra sem mexer no que existe:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build --wait
```

O [`docker-compose.prod.yml`](docker-compose.prod.yml) muda só o necessário: força `OPENWEATHER_MODE=live` (sem chave a aplicação não sobe, em vez de servir dados simulados), tira as portas do banco e da API do host, publica o painel só em `127.0.0.1` e limita o tamanho dos logs. O Nginx do host termina o HTTPS (Let's Encrypt, domínio do nip.io) e repassa para o painel; a configuração está em [`deploy/nginx.conf`](deploy/nginx.conf).

Como a demonstração é pública e a cota da OpenWeather é minha, o Nginx limita `POST` a 6 por minuto por IP, limita a 10 as leituras que consultam a OpenWeather na hora (geocodificação e previsão de qualidade do ar) e recusa `DELETE` e o backfill. Cadastrar cidade e coletar agora continuam abertos para quem quiser testar.

## Onde ler mais

- [`docs/DECISOES.md`](docs/DECISOES.md): o que escolhi, o que descartei, o que pago por cada escolha e o que mudaria em outra escala.
- [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md): contêineres, camadas, uma ingestão passo a passo, modelo de dados e estrutura do código.
- [`docs/OPENWEATHER.md`](docs/OPENWEATHER.md): endpoints usados, plano gratuito, peculiaridades da API e como o simulador funciona.

## Limitações

- A previsão guarda só o valor mais recente de cada horário, então não dá para medir o erro de previsão ao longo do tempo. Para isso seria preciso versionar por rodada.
- O resumo diário usa o deslocamento de fuso atual da cidade. Onde há horário de verão, dias da outra estação saem 1 hora deslocados; guardar o fuso IANA resolveria. O Brasil não tem horário de verão hoje.
- A chuva do resumo diário é o maior `rain.1h` do dia, não uma soma: `rain.1h` já é o acumulado da última hora, e somar leituras a cada 10 minutos contaria a mesma chuva várias vezes.
- Não há autenticação de usuários. O `ADMIN_TOKEN` só protege a cota da OpenWeather contra escrita anônima.
- Os exemplos fixos de previsão e de geocodificação (`tests/fixtures/samples/`) seguem o formato documentado, porque a documentação não traz o exemplo completo. O teste de contrato já roda contra respostas reais, gravadas em 21/12/2026.

Com mais tempo, eu faria: previsão versionada por rodada, fuso IANA, métricas Prometheus (latência e erros por endpoint da OpenWeather, duração da ingestão), partição mensal das séries quando o volume pedir (gatilhos em `docs/DECISOES.md`) e publicação da imagem no GitHub Container Registry pelo CI.
