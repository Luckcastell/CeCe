# Evaluación de modelos — 2026-09-28-listar-2

2 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 67% (6) | 69.6 s | 81.6 s | 46.1 s | 50% | 7.5 | 3.8 GB | no |

## Acierto por caso

| Modelo | listar_mails | listar_por_nombre |
|---|---|---|
| `qwen3:4b-instruct` | 100% | 33% |
