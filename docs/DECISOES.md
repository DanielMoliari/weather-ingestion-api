# Decisões e trade-offs

O que decidi, o que descartei, o que pago por isso e o que mudaria em outra escala.

## 1. Decisões

| Decisão | Alternativa descartada | O que eu pago |
| --- | --- | --- |
| Python, FastAPI e SQLAlchemy 2 assíncrono (asyncpg). A carga é quase toda espera de rede, e o FastAPI gera o OpenAPI dos mesmos modelos que validam a entrada | Flask ou Django REST (síncronos); Node | Código assíncrono pede cuidado com sessões e chamadas bloqueantes; não há nenhuma aqui |
| Cinco tabelas (`locations`, uma por fonte e `ingestion_runs`) | Uma tabela larga, ou uma genérica `(tipo, json)` | Mais migração e mais mapeamento. Em troca, cada fonte tem chave natural e regra de escrita próprias: observação é imutável, previsão é sobrescrita, qualidade do ar tem histórico horário |
| Colunas tipadas mais `raw` JSONB em cada leitura | Só colunas, ou só JSON | ~1–2 KB de disco por linha. O plano gratuito não devolve o clima passado, então um campo que eu não mapeei hoje estaria perdido sem o JSON original |
| Unicidade por `(location_id, observed_at)` e escrita com `ON CONFLICT` | `SELECT` antes do `INSERT` | Nada. O `SELECT` antes tem corrida quando duas ingestões se cruzam |
| Previsão com `ON CONFLICT DO UPDATE`, contando inseridos e atualizados por `RETURNING (xmax = 0)` | Apagar e regravar a previsão da cidade | Perco a história da previsão. Apagar e regravar deixa a cidade sem previsão por um instante |
| Latitude e longitude arredondadas em 4 casas (~11 m) antes da unicidade | Coordenada como veio | Dois pontos a menos de ~11 m viram o mesmo lugar, que é o que eu quero: não duplicar a cidade por ruído de GPS |
| `timestamptz` em tudo, sessão do banco em UTC | `timestamp` sem fuso | Nada. A OpenWeather entrega Unix UTC, e guardar com fuso evita a dúvida "de que fuso é essa hora?" |
| Migrações Alembic escritas à mão, com `alembic check` nos testes | `metadata.create_all()` na subida | Um passo a mais na subida (o serviço `migrate`). Em troca o esquema evolui sem perder dados |
| Advisory lock do PostgreSQL para uma ingestão por vez | Trava em arquivo ou memória; Redis | Só vale com um banco, que é o caso. Trava em memória não cobre worker e API juntos, nem réplicas |
| Falha isolada por cidade e por fonte, com status `partial` e erros gravados | Abortar no primeiro erro | A rodada pode terminar meio certa, e por isso o relatório diz o que faltou |
| Execução que morre no meio vira `failed` na rodada seguinte (quem tem a trava sabe que todo `running` é órfão) | Deixar `running` para sempre | Nada |
| Worker em processo separado, com parada limpa no `SIGTERM` | Agendador dentro da API (`BackgroundTasks`, APScheduler) | Um contêiner a mais. Com o agendador na API, cada réplica agendaria de novo e um reinício perderia o ciclo |
| `POST /ingestions` síncrono, devolvendo o relatório | 202 e fila | A requisição dura o tempo da ingestão: dezenas de milissegundos por cidade no modo simulado, poucos segundos com a API real. Para centenas de cidades, a saída seria 202 mais `GET /ingestions/{id}` (seção 3) |
| Cadastro de cidade já busca os dados | Esperar o próximo ciclo do worker | A primeira chamada faz ~3 requisições à OpenWeather. Se outra ingestão estiver rodando, o cadastro não espera e o worker cobre |
| Retry só em falha transitória (timeout, conexão, 429, 5xx), com _backoff_ exponencial, _full jitter_, teto de 8 s e respeito ao `Retry-After` | Retry em qualquer erro, ou retry fixo | Com 3 novas tentativas, uma requisição que falha soma até ~3,5 s de espera, fora os timeouts. 401 e 404 não melhoram repetindo, e retry sincronizado piora a sobrecarga |
| _Token bucket_ a 50 chamadas/min (o limite gratuito é 60) | Confiar no 429 da OpenWeather | Ingestões grandes ficam mais lentas de propósito. Passar do limite pode bloquear a chave, segundo a própria OpenWeather |
| Contrato da OpenWeather em modelos Pydantic com `extra="allow"`: campo obrigatório que some falha com `OpenWeatherContractError` (sem retry), campo novo passa e vai para o `raw` | `dict` solto, ou rejeitar campo desconhecido | Os modelos precisam acompanhar a API. Rejeitar campo novo quebraria a ingestão a cada mudança aditiva deles |
| Modo simulado no transporte HTTP (`httpx.MockTransport`), com dados determinísticos por coordenada e janela de tempo | Um cliente falso com outra implementação; exigir chave para rodar | Tenho que manter o simulador fiel. Um teste valida as respostas simuladas com o mesmo contrato das fixtures, e `make record-fixtures` troca as fixtures por respostas reais |
| Erros em _problem details_ (RFC 9457), com `code` estável e `request_id`, traduzidos num só lugar. Falha da OpenWeather vira 502 ou 503, não 500 | Mensagens livres por rota | Toda exceção nova precisa de um `code`. Em troca, quem chama sabe se deve tentar de novo (`Retry-After`) e de quem é a falha |
| Paginação por cursor (`observed_at` codificado) nas séries; `offset` só na lista de cidades | `OFFSET` em tudo | Não dá para pular para a página 37. Em troca a página não repete nem pula itens quando chegam leituras novas, e o custo não cresce com a profundidade |
| `ADMIN_TOKEN` opcional só nas escritas, comparado em tempo constante | Sem proteção; OAuth | Não é autenticação de usuário. Escrita dispara chamadas à OpenWeather, e a cota é minha |
| Contêiner sem root, sistema de arquivos só leitura, sem _capabilities_, imagem em dois estágios com `uv.lock` | Imagem única como root | Build um pouco mais longo na primeira vez |

### Painel

O enunciado não pede tela. Fiz uma só, para quem avalia ver os dados sem montar requisições.

| Decisão | Alternativa descartada | O que eu pago |
| --- | --- | --- |
| React com TypeScript e Vite, sem framework de servidor | Next.js; Django templates | Sem renderização no servidor, que aqui não faz falta (tela interna, sem SEO). Next traria um processo Node a mais |
| Nginx serve o build e faz proxy para a API, na mesma origem | Servir o build pelo FastAPI; origens separadas com CORS | Um contêiner a mais. Em troca não há CORS, a API não carrega estáticos, os assets com hash ganham cache de 1 ano e o `X-Request-ID` liga o log do Nginx ao da API |
| Tipos do cliente gerados do OpenAPI (`openapi-typescript`, `openapi-fetch`) | Tipos escritos à mão | Rodar `make api-docs` quando a API muda. O CI falha se os tipos commitados não batem com o OpenAPI |
| `GET /overview`: todas as cidades com a última leitura numa consulta (subconsultas correlacionadas que usam o índice único) | Uma requisição por cidade na lista lateral | Uma rota a mais. Sem ela a lista faria N+1 chamadas HTTP |
| TanStack Query com cache de 1 a 5 min e lista atualizada a cada 2 min só com a aba visível | Polling curto; WebSocket | O dado muda a cada 10 min, no ritmo do worker; atualizar mais rápido só gastaria requisição |
| Gráfico carregado sob demanda | Um pacote só | A previsão aparece um instante depois do resto. Recharts e Motion somam ~170 KB comprimidos; fora do pacote inicial, a primeira pintura cai de ~275 KB para ~100 KB |
| Componentes próprios, EvilCharts no gráfico, ícones guardados no projeto | Biblioteca de componentes completa; ícones por CDN | Mais CSS à mão. Ícone por CDN quebraria a política de segurança (CSP) e o uso sem internet |

### Por que FastAPI, se a vaga é Django

A vaga pede Python e Django e lista FastAPI entre os diferenciais. Escolhi FastAPI por três motivos. É uma API sem telas nem usuários, então o que o Django mais oferece (admin, autenticação, formulários, templates) ficaria parado. O trabalho é quase todo espera de rede, e FastAPI com SQLAlchemy assíncrono e asyncpg cobre isso de ponta a ponta. E o OpenAPI sai dos mesmos modelos que validam a entrada, o que me deixou gerar os tipos do painel; no Django isso pede DRF, drf-spectacular e uma segunda camada de serializers.

O desenho não depende do framework: serviços, repositórios, cliente da OpenWeather e ingestão passariam para um projeto Django quase como estão. Mudaria a camada HTTP (views do DRF no lugar dos routers) e o ORM, com os mesmos `ON CONFLICT` via `bulk_create(update_conflicts=True)`.

## 2. Regras de negócio

- **Observação:** uma linha por cidade e por `dt` da OpenWeather, que é o horário da medição, não o da coleta (`fetched_at`).
- **Previsão:** 40 pontos (5 dias × 8 por dia). Cada horário guarda o valor da rodada mais recente. Por padrão, `GET /forecast` devolve só horários futuros.
- **Qualidade do ar:** AQI da OpenWeather, de 1 (boa) a 5 (muito ruim), e concentrações em μg/m³. A API às vezes manda o AQI como `1.0`; guardo como inteiro.
- **Resumo diário:** agrupa pelo dia local, somando o deslocamento de fuso da cidade ao instante UTC. A média é arredondada no banco (`numeric`) para não expor erro de ponto flutuante, e a condição predominante é a moda (`mode() WITHIN GROUP`). O intervalo máximo é de 92 dias.
- **Chuva no resumo:** máximo de `rain.1h`, não soma. O campo é o acumulado da última hora, e o worker coleta a cada 10 minutos.

## 3. E se a escala fosse outra?

Hoje são poucas cidades e uma leitura a cada 10 minutos. Por cidade e por ano dá até ~52 mil observações, outras ~52 mil leituras de qualidade do ar (o `dt` da OpenWeather avança a cada ~10 minutos nas duas) e ~2,9 mil pontos de previsão (8 horários novos por dia; os que já passaram ficam). O que não fiz foi escolha minha, e cada linha traz o gatilho que a justificaria.

| O que não fiz | Gatilho | Como seria |
| --- | --- | --- |
| Fila para a ingestão (`POST` devolvendo 202) | Mais de ~50 cidades, ou ingestão passando de ~10 s | Fila (Postgres com `SKIP LOCKED`, SQS ou RabbitMQ), workers por cidade, `GET /ingestions/{id}` para acompanhar |
| Índices além das chaves únicas | Consultas que não começam por `location_id` | As chaves `(location_id, observed_at)` já servem as consultas de hoje, inclusive a ordenação. Medir com `EXPLAIN ANALYZE` antes de criar |
| Particionamento | Dezenas de milhões de linhas (~1.000 cidades por um ano) | Partição mensal por `observed_at`, retenção com `DROP PARTITION`, índice BRIN no tempo |
| Pré-agregação do resumo diário | Resumo acima de ~200 ms | Tabela diária alimentada no fim de cada ingestão, ou _continuous aggregate_ do TimescaleDB |
| Cache nas leituras | Muitos clientes lendo a mesma cidade | TTL curto e `ETag` com base no `observed_at` mais recente |
| Cota compartilhada entre processos | Várias réplicas do worker | O _token bucket_ é por processo; com réplicas, uma cota no Redis ou no próprio Postgres |
| Chamada em lote para muitas cidades | Centenas de cidades | O plano gratuito não tem chamada em lote: One Call, plano pago, ou menos frequência por cidade |
| Previsão versionada | Precisar medir o erro de previsão | Chave `(location_id, forecast_for, issued_at)` e uma visão com a mais recente |
| Autenticação de usuários | Expor a API publicamente | OIDC num gateway e escopos por rota |
| Observabilidade | Operação em produção | Métricas Prometheus, _traces_ OpenTelemetry nas chamadas à OpenWeather e ao banco, alerta para ingestão `failed` |

## 4. Perguntas prováveis

**Por que não guardar só o JSON?**
Consultar e agregar JSON é mais lento e não garante tipo nem faixa. As colunas resolvem o uso de hoje, e o JSON cobre o que ainda não sei.

**E se a OpenWeather mudar o formato?**
Campo novo entra no `raw` e nada quebra. Campo obrigatório que some ou muda de tipo faz a fonte daquela cidade falhar com `OpenWeatherContractError`; o resto da ingestão continua e o erro vai para o relatório. `make check-openweather` mostra o que divergiu.

**E se duas réplicas da API e o worker ingerirem ao mesmo tempo?**
Só um pega o _advisory lock_. Os outros recebem 409 (API) ou pulam o ciclo (worker). Sem a trava, a escrita continuaria idempotente: o pior caso seria chamada duplicada à OpenWeather, não dado duplicado.

**Por que não Celery ou APScheduler?**
Para um laço "a cada N minutos" com trava no banco, um processo com `asyncio` basta e não pede broker. Celery entra quando houver fila de verdade (seção 3).

**Por que `float` e não `numeric` nas medições?**
São medições com 2 casas, usadas em média, mínimo e máximo, e `float` serve. Uso `numeric` só onde arredondo para exibir, na média do resumo.
