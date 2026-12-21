# OpenWeather: o que é usado e como

Levantamento feito na documentação oficial em dezembro de 2026 ([preços](https://openweathermap.org/price), [clima atual](https://openweathermap.org/current), [previsão](https://openweathermap.org/forecast5), [geocodificação](https://openweathermap.org/api/geocoding-api), [qualidade do ar](https://openweathermap.org/api/air-pollution), [FAQ](https://openweathermap.org/faq)).

## Plano gratuito

- **60 chamadas por minuto e 1.000.000 por mês.** Acima disso o acesso pode ser bloqueado temporariamente. O cliente limita a 50/min (`OPENWEATHER_CALLS_PER_MINUTE`).
- **Inclui:** clima atual, previsão de 5 dias a cada 3 h, qualidade do ar (atual, previsão e histórico), geocodificação e mapas.
- **Não inclui:** histórico de clima, previsão horária de 4 dias e diária de 16 dias. A **One Call 3.0** é uma assinatura à parte, que pede cartão mesmo tendo 1.000 chamadas/dia grátis, e a própria OpenWeather a marca como "em breve descontinuada"; por isso não é usada.
- **Chave nova:** ativa sozinha em até 2 horas, depois de confirmar o e-mail. Antes disso a API responde 401.

## Os 8 endpoints

Base: `https://api.openweathermap.org`. A chave vai em `appid` na _query string_ (exigência da API).

| Endpoint | Parâmetros usados | Uso no projeto |
| --- | --- | --- |
| `GET /data/2.5/weather` | `lat`, `lon`, `units=metric`, `lang=pt_br` | Ingestão: tabela `weather_observations` |
| `GET /data/2.5/forecast` | `lat`, `lon`, `units`, `lang` (`cnt` opcional) | Ingestão: tabela `forecast_entries` (40 pontos) |
| `GET /data/2.5/air_pollution` | `lat`, `lon` | Ingestão: tabela `air_quality_readings` |
| `GET /data/2.5/air_pollution/history` | `lat`, `lon`, `start`, `end` (Unix UTC) | `POST .../air-quality/backfill` (dados desde 27/11/2020) |
| `GET /data/2.5/air_pollution/forecast` | `lat`, `lon` | `GET .../air-quality/forecast` (4 dias, por hora, não armazenada) |
| `GET /geo/1.0/direct` | `q=cidade,estado,país`, `limit` (até 5) | Cadastro por nome e `GET /geocoding/direct` |
| `GET /geo/1.0/reverse` | `lat`, `lon`, `limit` | Cadastro por coordenadas e `GET /geocoding/reverse` |
| `GET /geo/1.0/zip` | `zip=CEP,país` | Cadastro por CEP e `GET /geocoding/zip` |

**Por que coordenadas, e não `q=cidade` no `/weather`:** a busca por nome, CEP e id de cidade dentro dos endpoints de clima está **descontinuada** ("_bug fixing and updates are no longer available_"). O caminho recomendado é geocodificar uma vez e consultar por `lat`/`lon`, que é o que o cadastro faz.

## Peculiaridades que o código trata

| Peculiaridade | Onde aparece | Tratamento |
| --- | --- | --- |
| `cod` é número no `/weather` (`200`) e texto no `/forecast` e nos erros (`"200"`, `"404"`) | vários | `cod: int \| str` no contrato; o código não decide nada por ele, só pelo status HTTP |
| `rain` e `snow` só aparecem quando há precipitação; a chave é `"1h"` no clima atual e `"3h"` na previsão | `/weather`, `/forecast` | Campos opcionais com _alias_; viram `NULL` |
| `wind.gust` e `visibility` são opcionais | `/weather`, `/forecast` | `NULL` |
| `aqi` vem como `1` em um exemplo e `1.0` em outro | `/air_pollution*` | Aceito como inteiro 1–5 (teste dedicado) |
| `coord` é objeto `{lat, lon}` no clima e lista `[lon, lat]` na qualidade do ar | `/weather` × `/air_pollution` | O contrato aceita os dois; o projeto usa as coordenadas da cidade cadastrada |
| No histórico, os itens podem vir em ordem decrescente | `/air_pollution/history` | A ordem é irrelevante: cada item é gravado pela sua chave `(cidade, dt)` |
| Unidade padrão é Kelvin | todos de clima | O cliente sempre manda `units=metric` (°C, m/s) |
| `timezone` é o deslocamento em segundos, não o nome IANA | `/weather` | Guardado em `locations.timezone_offset_seconds` e usado no resumo diário |
| O clima atual muda a cada ~10 min e repete o mesmo `dt` nesse intervalo | `/weather` | Chave única `(cidade, observed_at)`: coletas repetidas não duplicam |
| Cidade inexistente no `/geo/1.0/direct` devolve `200` com lista vazia, não 404 | geocodificação | O serviço converte em `404 place_not_found` |

## Erros da API

| HTTP | Significado (FAQ da OpenWeather) | O cliente faz |
| --- | --- | --- |
| 401 | Chave ausente, errada, ainda não ativada, ou API fora da assinatura | Não repete; `OpenWeatherAuthError` (502 para quem chamou a nossa API) |
| 404 | Endpoint, local ou parâmetro não encontrado | Não repete; `OpenWeatherNotFoundError` |
| 400 | Parâmetro inválido | Não repete; `OpenWeatherBadRequestError` |
| 429 | Limite atingido | Repete com _backoff_, respeitando `Retry-After`; depois 503 |
| 5xx, timeout, conexão | Instabilidade | Repete com _backoff_ exponencial e _jitter_; depois 502 |
| 200 com corpo fora do contrato | Mudança na API | Não repete; `OpenWeatherContractError`, com os campos que divergiram |

## Modo simulado

Sem `OPENWEATHER_API_KEY` (ou com `OPENWEATHER_MODE=fake`), o cliente usa `build_fake_transport()` (`src/weather_api/openweather/fake.py`) no lugar da rede:

- responde os mesmos 8 caminhos, com a mesma estrutura e os mesmos tipos, e exige `appid` como a API real (chave errada → 401 no mesmo formato);
- conhece 17 cidades (13 brasileiras, Londres, Lisboa, Nova York e Tóquio) para geocodificação e devolve lista vazia para o resto, como a API real;
- gera valores plausíveis e **determinísticos** por coordenada e janela de tempo: temperatura que varia com a latitude e com a hora local, umidade inversa à temperatura, chuva em ~20% das janelas, AQI calculado a partir do PM2,5;
- reproduz o comportamento de tempo: `dt` em janelas de 10 minutos, previsão em passos de 3 h, qualidade do ar por hora.

Um teste valida cada resposta simulada com o **mesmo contrato** das fixtures. Assim, se o simulador se afastar do formato real, o teste quebra.

## Com a chave em mãos

```bash
# no .env
OPENWEATHER_API_KEY=sua-chave

make check-openweather    # chama os 8 endpoints reais e valida cada resposta
make record-fixtures      # grava as respostas reais em tests/fixtures/openweather/
uv run pytest             # o contrato passa a ser validado contra respostas reais
docker compose up -d --build --wait   # a API sobe em modo live
```

Há dois conjuntos de fixtures:

- `tests/fixtures/samples/`: exemplos da documentação, fixos. Os testes de mapeamento conferem valores exatos neles (por exemplo, `rain.1h = 2.73`). Os de clima atual, CEP e qualidade do ar são copiados da documentação; os de previsão e geocodificação direta e reversa seguem o formato documentado, porque a página não mostra o exemplo completo.
- `tests/fixtures/openweather/`: respostas usadas só no teste de contrato. O `make record-fixtures` sobrescreve estas com respostas reais, sem afetar os outros testes.
