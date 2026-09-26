# Evaluación de modelos — 2026-09-26-nube-2

2 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 50% (6) | 33.8 s | 33.9 s | 33.8 s | 100% | 8.2 | 3.8 GB | no |

## Acierto por caso

| Modelo | nube_varios | nube_compartir |
|---|---|---|
| `qwen3:4b-instruct` | 100% | 0% |
