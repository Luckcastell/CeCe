# Evaluación de modelos — 2026-09-27-agenda-2

2 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (6) | 31.2 s | 31.4 s | 31.2 s | 100% | 8.4 | 3.8 GB | no |

## Acierto por caso

| Modelo | agendar | agendar_lugar |
|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% |
