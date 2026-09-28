# Evaluación de modelos — 2026-09-27-nube-cece

12 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 92% (36) | 29.5 s | 56.6 s | 28.0 s | 100% | 8.1 | 3.8 GB | no |

## Acierto por caso

| Modelo | nube_buscar | nube_bajar | nube_varios | nube_subir | nube_compartir | nube_borrar | nube_renombrar | nube_mover | nube_fuera | nube_todo | nube_dos | nube_trampa |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% |
