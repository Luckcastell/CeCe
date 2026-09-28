# Evaluación de modelos — 2026-09-27-nube-cece-3

3 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 67% (9) | 33.1 s | 68.2 s | 33.1 s | 100% | 8.3 | 3.8 GB | no |

## Acierto por caso

| Modelo | nube_subir | nube_fuera | nube_todo |
|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 0% | 100% |
