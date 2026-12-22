# Helpdesk com IA resiliente

Entrega do desafio **Arquitetura na Era da IA**. A aplicação evoluiu de quatro
integrações diretas com SDKs para um desenho orientado a capacidades lógicas, com
LiteLLM self-hosted, governança, fallback e modos de execução adequados a cada feature.

O histórico é intencional:

| Referência | Estado |
|---|---|
| `v1-coupled` | aplicação recebida, com testes de caracterização |
| `v2-decoupled` | mesma API síncrona da v1, já atrás do gateway |
| `main` | versão final: F1/F4 síncronas, F2 streaming e F3 assíncrona |

## Visão geral

O `app/` depende da porta `LLMPort` e solicita uma de quatro capacidades:
`classify`, `suggest`, `topics` ou `extract`. O único código que chama o gateway é
`app/helpdesk/adapters/gateway.py`; somente `main.py` cria o adaptador e o injeta nas
features.

O serviço `gateway` escolhe provider, modelo físico, credencial, timeout, retry e
fallback. O `app` recebe apenas `GATEWAY_URL` e a virtual key do gateway; nunca recebe
as chaves `FAKE_*`.

Quando um provider primário falha, o gateway tenta até duas vezes no destino e segue
para o `large` equivalente do outro provider. Quando os dois `large` falham, F1 usa o
modelo `mini`; F2, F3 e F4 falham explicitamente para não entregar uma resposta
degradada a um consumidor que pode agir sobre ela.

## Como rodar

Pré-requisitos: Docker e Docker Compose v2.

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
# {"status":"ok"}
```

Não há passo manual de provisionamento: `gateway-setup` cria as virtual keys depois que
o gateway fica saudável. A porta `4000` é publicada em `localhost` para os testes de
governança abaixo; a aplicação usa o mesmo serviço internamente.

Testes de caracterização, contra a borda oficial:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r tests/characterization/requirements.txt
pytest tests/characterization/ -q
```

A suíte fixa campos e valores das quatro features. Ela é idêntica entre
`v1-coupled` e `v2-decoupled`; na `main`, os testes de F2 e F3 usam os novos contratos
de streaming e resposta assíncrona.

Métrica de acoplamento:

```bash
pip install -r metrics/requirements.txt
python metrics/measure.py app/helpdesk/ main
```

O comando grava `metrics/results/main.csv` e `main.png`. Para medir uma tag:

```bash
git worktree add ../v1 v1-coupled
python metrics/measure.py ../v1/app/helpdesk/ v1-coupled
git worktree remove ../v1
```

## Diagnóstico da v1

O diagnóstico foi reproduzido pela borda, com `provider-fake` como fonte de evidência.
As saídas completas estão em [docs/diagnostico-v1.md](docs/diagnostico-v1.md).

### A. O relatório excede a paciência da borda

```bash
curl -s -o /dev/null -w "HTTP %{http_code}\n" --max-time 60 \
  -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' \
  -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

- **Observado:** `504` em aproximadamente 30 segundos. Os lotes continuavam
  aparecendo em `/admin/calls` depois que o cliente havia desistido.
- **Causa:** `report.py` processava aproximadamente 34 lotes em série; `main.py`
  só devolvia o corpo depois do último lote.

### B. A sugestão congela a tela

```bash
curl -s -X POST localhost:8000/tickets/reply-suggestion \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido não chegou, urgente"}'
```

- **Observado:** texto inteiro depois de aproximadamente 16 segundos, sem bytes
  intermediários.
- **Causa:** `llm.py` chamava o provider sem `stream=True`; `main.py` devolvia o
  objeto completo.

### C. Um provider derruba parte do helpdesk

```bash
curl -s -X POST localhost:8090/admin/failures \
  -H 'Content-Type: application/json' \
  -d '{"provider":"anthropic","mode":"error_500"}'
curl -s -o /dev/null -w "F2 %{http_code}\n" \
  -X POST localhost:8000/tickets/reply-suggestion \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-1","text":"teste"}'
```

- **Observado:** F2/F3 retornavam `500`; uma chamada podia gerar retries adicionais
  dos SDKs e não existia fallback para o outro provider.
- **Causa:** F1/F4 estavam ligadas à OpenAI e F2/F3 à Anthropic em `config.py`
  e `llm.py`.

### D. Trocar modelo exige deploy

```bash
grep -n 'MODEL' app/helpdesk/config.py
```

- **Observado:** os nomes físicos dos modelos estavam no código.
- **Causa:** cada feature recebia `*_MODEL` de `config.py`. Trocar o modelo exigia
  editar o código, reconstruir e reiniciar `app`.

## Métrica

O script segue exatamente a régua do desafio: cada módulo `.py` é um componente;
dependências internas contam em Ca/Ce; classes `Protocol` ou `ABC` determinam A;
`I = Ce / (Ce + Ca)` e `D = |A + I - 1|`.

| Versão | Evidência |
|---|---|
| v1 | `metrics/results/v1-coupled.csv` e `v1-coupled.png` |
| v2 | `metrics/results/v2-decoupled.csv` e `v2-decoupled.png` |
| main | `metrics/results/main.csv` e `main.png` |

Principais mudanças:

- `llm` (D `0,80`) foi eliminado.
- `ports` entrou com A `1,00` e D `0,00`.
- `adapters.gateway` ficou isolado com Ca `1`, Ce `1` e D `0,50`.
- Ca de `config` caiu de 6 para 2.
- Nenhuma feature e nenhum componente que chama o gateway está na zona de dor.

`schemas`, `config` e `jobs` são as únicas exceções declaradas: são componentes
concretos e estáveis por natureza, conforme
[ADR 0005](docs/adr/0005-leitura-da-metrica.md).

## Tabela de capacidades

| Capacidade | Feature | Primário | Fallback técnico | Sem `large` | Máx. por destino |
|---|---|---|---|---|---:|
| `classify` | F1 | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | `openai/gpt-fake-mini` | 2 |
| `suggest` | F2 | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | falha explícita | 2 |
| `topics` | F3 | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | falha explícita | 2 |
| `extract` | F4 | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | falha explícita | 2 |

O mapeamento está em `gateway/config.yaml`; os nomes físicos não aparecem em `app/`.
`500` e `429` recebem um retry; timeout não é retentado no mesmo destino.

## Tabela de fallback

| Feature | Comportamento sem nenhum `large` |
|---|---|
| F1 | `200`; usa `gpt-fake-mini` |
| F2 | `200` SSE, seguido de `event: error`; nenhuma sugestão degradada |
| F3 | job chega a `state: failed`, com `reason`, em até 60 s |
| F4 | `500`; nenhum campo parcial é devolvido à automação |

A comparação `large`/`mini` está no
[ADR 0003](docs/adr/0003-politica-de-fallback.md): `classify` e `topics` foram
equivalentes; `suggest` caiu de 2.424 para 1.066 caracteres; `extract` perdeu
`product`.

## Fluxos

| Feature | Modo | Limite da entrega |
|---|---|---|
| F1 Classificação | síncrono | resultado em até 3 s; sucesso ou erro em até 15 s em falha |
| F2 Sugestão | streaming SSE | primeiro trecho em até 1,5 s |
| F3 Relatório | assíncrono | `202` em até 1 s; resultado cobre 5.000 tickets |
| F4 Extração | síncrono | sucesso ou erro em até 15 s em falha |

### F1 — classificação síncrona

```bash
curl -s -X POST localhost:8000/tickets/classification \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-1","text":"Fui cobrado duas vezes"}'
```

Resposta: `{"ticket_id":"TK-1","category":"payment","priority":"high"}`.

### F2 — sugestão em streaming

```bash
curl -N -X POST localhost:8000/tickets/reply-suggestion \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-1","text":"Meu pedido não chegou"}'
```

O conteúdo é entregue em eventos `data: {"chunk":"..."}` e termina com:

```text
event: end
data: {"ticket_id":"TK-1"}
```

Com o primário em `midstream_error`, o cliente recebe `event: error` dentro do mesmo
stream; o status HTTP permanece `200`, porque já foi enviado.

### F3 — relatório assíncrono

```bash
headers=$(mktemp)
curl -s -D "$headers" -o /dev/null \
  -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' \
  -d '{"start":"2026-08-01","end":"2026-08-31"}'

status=$(awk 'tolower($1)=="location:" {gsub("\r","",$2); print $2}' "$headers")
retry=$(awk 'tolower($1)=="retry-after:" {gsub("\r","",$2); print $2}' "$headers")
echo "$status $retry"
curl -s localhost:8000"$status"
```

O `POST` retorna `202`, `Location` e `Retry-After`. Durante a execução, o status retorna
`200` com `state: running` e `progress`. Quando termina, retorna `303` para
`/reports/topics/{job_id}`. O resultado final contém `total_tickets: 5000`.

### F4 — extração síncrona

```bash
curl -s -X POST localhost:8000/tickets/extraction \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-1","text":"Trocar o pedido #605065"}'
```

Resposta: `{"ticket_id":"TK-1","order_number":"#605065","product":null}`.

## Troca de modelo

1. Em `gateway/config.yaml`, altere apenas o `model` do `model_name` desejado.
2. Reinicie somente o gateway:

```bash
docker compose up -d gateway
```

3. Faça uma nova chamada pela borda e confira `/admin/calls`.

O container `app` não é reconstruído nem reiniciado. Os preços customizados do novo
modelo devem continuar declarados em `input_cost_per_token` e
`output_cost_per_token`.

## Roteiro de governança

Carregue as chaves de `.env`:

```bash
set -a
. ./.env
set +a
curl -s -X POST localhost:8090/admin/reset >/dev/null
```

### Limite de requisições

```bash
for i in 1 2 3; do
  curl -s -o /dev/null -w "req $i -> %{http_code}\n" \
    -X POST localhost:4000/chat/completions \
    -H "Authorization: Bearer $GATEWAY_LIMITED_KEY" \
    -H 'Content-Type: application/json' \
    -d '{"model":"classify","messages":[{"role":"user","content":"TASK: classify\nteste"}]}'
done
# 200, 200, 429
```

A terceira requisição não aparece em `/admin/calls`.

### Orçamento

Os preços do provider simulado estão declarados em `gateway/config.yaml`, evitando
custo zero. A chave `GATEWAY_BUDGET_KEY` tem teto de US$ 0,001; uma chamada `suggest`
custa mais que isso.

```bash
before=$(curl -s localhost:8090/admin/calls | python -c \
  'import json,sys; print(len(json.load(sys.stdin)))')

curl -s -o /tmp/budget-1 -w "primeira -> %{http_code}\n" \
  -X POST localhost:4000/chat/completions \
  -H "Authorization: Bearer $GATEWAY_BUDGET_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"suggest","messages":[{"role":"user","content":"TASK: suggest\nMeu pedido não chegou"}]}'

sleep 2
curl -s -o /tmp/budget-2 -w "segunda -> %{http_code}\n" \
  -X POST localhost:4000/chat/completions \
  -H "Authorization: Bearer $GATEWAY_BUDGET_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"suggest","messages":[{"role":"user","content":"TASK: suggest\nMeu pedido não chegou"}]}'

after=$(curl -s localhost:8090/admin/calls | python -c \
  'import json,sys; print(len(json.load(sys.stdin)))')
echo "chamadas no provider: antes=$before depois=$after"
# A segunda chamada é recusada com 400/budget_exceeded.
# O contador cresce uma única vez.
```

## Mapa de decisões

| ADR | Nível | Decisão |
|---|---|---|
| [0001](docs/adr/0001-gateway-escolha-e-posicao.md) | solução | LiteLLM self-hosted entre `app` e providers |
| [0002](docs/adr/0002-capacidades-logicas-e-mapeamento.md) | software | capacidades lógicas e mapeamento físico |
| [0003](docs/adr/0003-politica-de-fallback.md) | solução | timeout, retry, fallback técnico e modelo fraco |
| [0004](docs/adr/0004-governanca-chaves-orcamentos-limites.md) | corporativa | chaves, orçamento e limite de requisições |
| [0005](docs/adr/0005-leitura-da-metrica.md) | software | leitura da Main Sequence e exceções |
| [0006](docs/adr/0006-servicos-extras-compose.md) | software | Postgres e provisionamento de keys |
| [0007](docs/adr/0007-modo-de-execucao-por-feature.md) | solução | síncrono, streaming e assíncrono por feature |

O plano, o piloto e o handoff para o agente estão em
[docs/refactoring-plan.md](docs/refactoring-plan.md).
