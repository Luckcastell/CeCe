# Evaluación de modelos — 2026-09-28-abm-contactos-2

3 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (9) | 24.7 s | 41.4 s | 24.7 s | 67% | 6.8 | 3.8 GB | no |

## Acierto por caso

| Modelo | sacar_telefono | borrar_google | borrar_dos_anas |
|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% |
