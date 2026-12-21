# Decisões e trade-offs

O que foi decidido, o que se descartou, o que se paga por isso e o que mudaria em outra escala.

## 1. Decisões

| Decisão | Alternativa descartada | O que se paga |
| --- | --- | --- |
| **Python + FastAPI + SQLAlchemy 2 assíncrono (asyncpg)**. A carga é quase toda espera de rede (OpenWeather e banco), e o FastAPI gera o OpenAPI a partir dos mesmos modelos que validam a entrada | Flask/Django REST (síncronos); Node | Código assíncrono exige cuidado com sessões e com chamadas bloqueantes; não há nenhuma neste projeto |
| **Cinco tabelas** (`locations`, uma por fonte e `ingestion_runs`), em vez de uma | Uma tabela larga com tudo, ou uma tabela genérica `(tipo, json)` | Mais migração e mais código de mapeamento. Em troca, cada fonte tem sua chave natural e sua regra de escrita: observação é imutável, previsão é sobrescrita, qualidade do ar tem histórico horário |
| **Colunas tipadas + `raw` JSONB** em cada leitura | Só colunas, ou só JSON | Espaço em disco (~1–2 KB por linha). O plano gratuito não devolve o clima passado; sem o JSON original, um campo não mapeado hoje estaria perdido para sempre |
| **Unicidade pela chave natural** `(location_id, observed_at)` e escrita com `ON CONFLICT` | Checar antes de inserir (`SELECT` e depois `INSERT`) | Nenhum; checar antes tem corrida entre o `SELECT` e o `INSERT` quando duas ingestões se cruzam |
| **Previsão com `ON CONFLICT DO UPDATE`**, contando inseridos e atualizados por `RETURNING (xmax = 0)` | Apagar e regravar a previsão da cidade | Perde-se a história da previsão (quanto ela errou). Apagar e regravar tem janela em que a cidade fica sem previsão |
| **Latitude e longitude arredondadas em 4 casas** (~11 m) antes da unicidade | Coordenada como veio | Dois pontos a menos de ~11 m viram o mesmo lugar, o que é o desejado: evita duplicar a cidade por ruído de GPS |
| **`timestamptz` em tudo e sessão do banco em UTC** | `timestamp` sem fuso | Nenhum. A OpenWeather entrega Unix UTC; guardar com fuso evita a classe inteira de erro "de que fuso é essa hora?" |
| **Migrações versionadas (Alembic)** escritas à mão e um teste que compara migração e modelos (`alembic check`) | `metadata.create_all()` na subida | Um passo a mais no deploy (o serviço `migrate`). Em troca o esquema evolui sem perder dados e a ordem das colunas é a que eu escolhi |
| **Advisory lock do PostgreSQL** para uma ingestão por vez | Trava em arquivo ou em memória; Redis | Só funciona com um banco, que é o caso. Trava em memória não vale entre o worker e a API, nem entre réplicas |
| **Falha isolada por cidade e por fonte**, com status `partial` e erros gravados na execução | Abortar a rodada no primeiro erro | A rodada pode terminar "meio certa"; por isso o relatório diz exatamente o que faltou |
| **Execução que morre no meio é fechada como `failed`** na próxima rodada (quem tem a trava sabe que qualquer `running` é órfã) | Deixar `running` para sempre | Nenhum |
| **Worker em processo separado** com parada limpa no `SIGTERM` | Agendador dentro da API (`BackgroundTasks`, APScheduler) | Um contêiner a mais. Com o agendador na API, cada réplica agendaria de novo e um reinício no meio perderia o ciclo |
| **`POST /ingestions` síncrono** (devolve o relatório pronto) | Devolver 202 e processar em fila | A requisição dura o tempo da ingestão: dezenas de milissegundos por cidade no modo simulado, poucos segundos com a API real. Para centenas de cidades, a resposta certa seria 202 + `GET /ingestions/{id}` (ver gatilhos) |
| **Cadastro de cidade já busca os dados** (`?ingest=true` por padrão) | Esperar o próximo ciclo do worker | A primeira chamada demora ~3 requisições à OpenWeather; em troca, quem cadastra vê dados na hora. Se outra ingestão estiver rodando, o cadastro não espera e o worker cobre |
| **Retry só para falhas transitórias** (timeout, conexão, 429, 5xx), _backoff_ exponencial com _full jitter_, teto de 8 s, respeitando `Retry-After` | Retry em qualquer erro; retry fixo | Com 3 novas tentativas, uma requisição que falha soma até ~3,5 s de espera, mais os timeouts. 401 e 404 não melhoram com nova tentativa, e retry sincronizado entre clientes piora a sobrecarga |
| **Token bucket a 50 chamadas/min** (o limite gratuito é 60) | Confiar no 429 da OpenWeather | Ingestões grandes ficam mais lentas de propósito. Estourar o limite pode bloquear a chave temporariamente, segundo a própria OpenWeather |
| **Contrato da OpenWeather em modelos Pydantic** com `extra="allow"`: campo obrigatório que some quebra com erro claro (`OpenWeatherContractError`, sem retry), campo novo passa e vai para o `raw` | `dict` solto; ou rejeitar campo desconhecido | Os modelos precisam acompanhar a API. Rejeitar campo novo quebraria a ingestão a cada mudança aditiva deles |
| **Modo simulado no transporte HTTP** (`httpx.MockTransport`), com dados determinísticos por coordenada e janela de tempo | Um cliente falso com outra implementação; ou exigir chave para rodar | Manter o simulador fiel. Mitigado por um teste que valida as respostas simuladas com o mesmo contrato das fixtures, e pelo `make record-fixtures`, que troca as fixtures por respostas reais |
| **Erros em _problem details_ (RFC 9457)** com `code` estável e `request_id`, e um único lugar que traduz erro de domínio em HTTP | Mensagens livres por rota | Disciplina: toda exceção nova precisa de um `code` |
| **Falha da OpenWeather vira 502/503, não 500** | Deixar estourar | Quem chama sabe se deve tentar de novo (`Retry-After`) e de quem é a culpa |
| **Paginação por cursor** (`observed_at` codificado) nas séries; `offset` só na lista de cidades | `OFFSET` em tudo | O cursor não permite "pular para a página 37". Em troca, a página não repete nem pula itens quando chegam leituras novas, e o custo não cresce com a profundidade |
| **`ADMIN_TOKEN` opcional** só nas escritas, comparado em tempo constante | Sem proteção; ou OAuth | Não é autenticação de usuário. Escrita dispara chamadas à OpenWeather, e a cota é minha |
| **Contêiner sem root, sistema de arquivos só leitura, sem _capabilities_**, imagem em dois estágios com dependências travadas (`uv.lock`) | Imagem única rodando como root | Build um pouco mais longo na primeira vez |
| **Sem comentários no código**: a intenção fica em nomes, tipos e testes | Comentários | Comentário envelhece sem aviso; teste que falha, não |

## 2. Regras de negócio

- **Observação:** uma linha por cidade e por `dt` da OpenWeather. O `dt` é o horário da medição, não o da coleta (`fetched_at`).
- **Previsão:** 40 pontos (5 dias × 8 por dia). Para cada horário previsto fica o valor da rodada mais recente. Por padrão, `GET /forecast` devolve só horários futuros.
- **Qualidade do ar:** AQI da OpenWeather, de 1 (boa) a 5 (muito ruim), e concentrações em μg/m³. A API às vezes manda o AQI como `1.0`; ele é guardado como inteiro.
- **Resumo diário:** agrupa pelo dia local, somando o deslocamento de fuso da cidade ao instante UTC. Média arredondada no banco (`numeric`) para não expor erro de ponto flutuante. A condição predominante é a moda (`mode() WITHIN GROUP`). O intervalo máximo é de 92 dias.
- **Chuva no resumo:** máximo de `rain.1h`, e não soma (o campo é o acumulado da última hora, e o worker coleta a cada 10 minutos).

## 3. E se a escala fosse outra?

Hoje: poucas cidades, uma leitura a cada 10 minutos. Por cidade e por ano são ~52 mil observações, ~2,9 mil leituras de qualidade do ar (uma por hora) e uma janela fixa de 40 pontos de previsão. Cada omissão abaixo é consciente, com o gatilho que a justificaria.

| O que **não** fiz | Gatilho | Como seria |
| --- | --- | --- |
| Fila para a ingestão (`POST` devolvendo 202) | Mais de ~50 cidades, ou ingestão passando de ~10 s | Fila (Postgres com `SKIP LOCKED`, ou SQS/RabbitMQ), workers consumindo por cidade, `GET /ingestions/{id}` para acompanhar |
| Índices além das chaves únicas | Consultas que não começam por `location_id` | As chaves `(location_id, observed_at)` já servem as consultas de hoje, incluindo a ordenação. Medir com `EXPLAIN ANALYZE` antes de criar |
| Particionamento | Dezenas de milhões de linhas (~1.000 cidades por um ano) | Partição mensal por `observed_at`, retenção com `DROP PARTITION`, índice BRIN no tempo |
| Pré-agregação do resumo diário | Resumo acima de ~200 ms | Tabela diária alimentada no fim de cada ingestão, ou _continuous aggregate_ do TimescaleDB |
| Cache nas leituras | Muitos clientes lendo a mesma cidade | TTL curto (os dados mudam a cada 10 min) e `ETag` com base no `observed_at` mais recente |
| Distribuir a cota entre processos | Várias réplicas do worker | O _token bucket_ é por processo; com várias réplicas, uma cota compartilhada no Redis ou no próprio Postgres |
| Uma chamada para muitas cidades | Centenas de cidades | O plano gratuito não tem chamada em lote; seria One Call ou plano pago, ou reduzir a frequência por cidade |
| Previsão versionada | Precisar avaliar o erro de previsão | Chave `(location_id, forecast_for, issued_at)` e uma visão com a mais recente |
| Autenticação de usuários | Expor a API publicamente | OIDC na frente (gateway) e escopos por rota |
| Observabilidade completa | Operação em produção | Métricas Prometheus, _traces_ OpenTelemetry nas chamadas à OpenWeather e ao banco, alertas de ingestão `failed` |

## 4. Perguntas prováveis

**Por que não guardar só o JSON?**
Consultar e agregar JSON é mais lento e não tem garantia de tipo ou faixa. As colunas resolvem o uso de hoje; o JSON resolve o uso que eu ainda não sei.

**O que acontece se a OpenWeather mudar o formato?**
Campo novo: entra no `raw` e nada quebra. Campo obrigatório que some ou muda de tipo: a fonte daquela cidade falha com `OpenWeatherContractError`, o resto da ingestão continua e o erro fica no relatório. `make check-openweather` mostra exatamente o que divergiu.

**E se duas réplicas da API e o worker rodarem ingestão ao mesmo tempo?**
Só uma pega o _advisory lock_; as outras recebem 409 (API) ou pulam o ciclo (worker). Mesmo sem a trava, a escrita é idempotente: o pior caso seria chamada duplicada à OpenWeather, não dado duplicado.

**Por que não Celery ou APScheduler?**
Para um laço "a cada N minutos" com trava no banco, um processo simples com `asyncio` resolve, sem um broker a mais para operar. Celery entra quando houver fila de verdade (ver gatilhos).

**Por que `float` e não `numeric` para as medições?**
São medições com 2 casas e servem para média, mínimo e máximo; `float` é exato o suficiente e mais leve. `numeric` entra só onde arredondo para exibir (a média do resumo).
