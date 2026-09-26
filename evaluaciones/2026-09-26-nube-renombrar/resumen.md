# Evaluación de modelos — 2026-09-26-nube-renombrar

4 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (12) | 53.9 s | 77.0 s | 31.1 s | 100% | 7.5 | 3.8 GB | no |

## Acierto por caso

| Modelo | nube_bajar | nube_borrar | nube_renombrar | nube_mover |
|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% |
