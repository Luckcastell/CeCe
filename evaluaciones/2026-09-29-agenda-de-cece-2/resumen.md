# Evaluación de modelos — 2026-09-29-agenda-de-cece-2

3 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 89% (9) | 21.2 s | 55.2 s | 21.2 s | 78% | 8.3 | 3.8 GB | no |

## Acierto por caso

| Modelo | listar_mails | solo_agenda_cece | contar_contactos |
|---|---|---|---|
| `qwen3:4b-instruct` | 67% | 100% | 100% |
