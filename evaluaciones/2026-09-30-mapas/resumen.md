# Evaluación de modelos — 2026-09-30-mapas

6 casos × hasta 2 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (12) | 34.0 s | 41.4 s | 34.0 s | 100% | 6.2 | 3.8 GB | no |

## Acierto por caso

| Modelo | donde_queda | como_llego | en_colectivo | trafico | horario_farmacia | farmacia_cerca |
|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% |
