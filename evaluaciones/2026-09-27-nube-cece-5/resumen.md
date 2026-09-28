# Evaluación de modelos — 2026-09-27-nube-cece-5

19 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (57) | 27.7 s | 36.7 s | 27.7 s | 100% | 8.4 | 3.8 GB | no |

## Acierto por caso

| Modelo | abrir | papelera | eliminar | nube_buscar | nube_bajar | nube_varios | nube_subir | nube_compartir | nube_borrar | nube_renombrar | nube_mover | nube_fuera | nube_todo | nube_dos | nube_trampa | copiar | renombrar | restaurar | vaciar_papelera |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
