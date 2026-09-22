# Evaluación de modelos — 2026-09-21-tarde

30 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 98% (90) | 13.1 s | 20.3 s | 12.4 s | 100% | 12.4 | 3.8 GB | no |

## Acierto por caso

| Modelo | hora | abrir | listar | papelera | papelera_cancelada | saludo | cuenta | volumen | recordatorio | apagar | dos_pasos | trampa | sin_herramienta | contexto | no_inventar | dia | volumen_mitad | media_hora | dos_herramientas | pregunta_papelera | no_apagues | dictado | crear | eliminar | sin_promesas | restaurado | crear_sin_comillas | restaurado_sin_aviso | te_confirmo | releer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 33% | 100% | 100% | 100% |
