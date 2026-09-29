# Evaluación de modelos — 2026-09-29-agenda-de-cece

5 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 80% (15) | 35.6 s | 79.4 s | 24.7 s | 80% | 7.9 | 3.8 GB | no |

## Acierto por caso

| Modelo | tengo_contacto | listar_mails | solo_agenda_cece | contar_contactos | listar_por_nombre |
|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 0% | 100% | 100% | 100% |
