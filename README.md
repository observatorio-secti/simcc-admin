# SIMCC Admin

## Endpoints

| Método | Rota | Acesso | Descrição |
|---|---|---|---|
| POST | `/datasets/exports` | admin | Exporta uma tabela do construtor de tabelas (`xlsx`, `csv` ou `parquet`). Repassa para `POST /v2/internal/datasets/exports` do simcc-back e devolve o link de download |

Erros de `/datasets/exports`:
- 422/404: do simcc-back, com a mensagem original.
- 502: URL não configurada, rede, chave interna recusada ou 5xx do simcc-back.
- 504: timeout (150 s).

## Configuração

| Variável | Uso |
|---|---|
| `SIMCC_API_URL` | URL base do simcc-back |
| `SIMCC_INTERNAL_API_KEY` | Chave do endpoint interno (a mesma `INTERNAL_API_KEY` do simcc-back) |

Veja `.env.example` para as demais.
