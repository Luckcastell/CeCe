# Evaluación de modelos — 2026-09-29-mapas-2

2 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (6) | 26.0 s | 34.8 s | 26.0 s | 100% | 6.9 | 3.8 GB | no |

## Acierto por caso

| Modelo | horario_farmacia | cierra_spotify |
|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% |
