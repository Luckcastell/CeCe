# Evaluación de modelos — 2026-09-25-tema-final

7 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (21) | 18.4 s | 28.9 s | 17.7 s | 100% | 8.4 | 3.8 GB | no |

## Acierto por caso

| Modelo | modo_oscuro | oscuro_compu | oscuro_escritorio | oscuro_cece | tus_colores | tema_sistema_cece | oscuro_despues |
|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
