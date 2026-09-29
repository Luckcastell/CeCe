# Evaluación de modelos — 2026-09-28-contactos-3

1 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (3) | 27.1 s | 27.1 s | 27.1 s | 100% | 8.2 | 3.8 GB | no |

## Acierto por caso

| Modelo | buscar_contacto |
|---|---|
| `qwen3:4b-instruct` | 100% |
