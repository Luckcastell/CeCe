# Evaluación de modelos — 2026-09-28-listar-3

3 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (9) | 50.0 s | 67.9 s | 50.0 s | 67% | 7.7 | 3.8 GB | no |

## Acierto por caso

| Modelo | tengo_contacto | listar_mails | listar_por_nombre |
|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% |
