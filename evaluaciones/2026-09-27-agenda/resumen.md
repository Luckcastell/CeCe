# Evaluación de modelos — 2026-09-27-agenda

8 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 88% (24) | 23.5 s | 30.9 s | 21.9 s | 100% | 8.3 | 3.8 GB | no |

## Acierto por caso

| Modelo | agenda_manana | agendar | agendar_lugar | borrar_evento | tareas_ver | tarea_agregar | tarea_hecha | recordatorio_no_es_evento |
|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 0% | 100% | 100% | 100% | 100% | 100% |
