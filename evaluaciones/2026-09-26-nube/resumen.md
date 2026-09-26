# Evaluación de modelos — 2026-09-26-nube

8 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 83% (24) | 22.8 s | 44.3 s | 22.7 s | 100% | 8.3 | 3.8 GB | no |

## Acierto por caso

| Modelo | nube_buscar | nube_bajar | nube_varios | nube_subir | nube_compartir | nube_borrar | nube_dos | nube_trampa |
|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 67% | 100% | 0% | 100% | 100% | 100% |
