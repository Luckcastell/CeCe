# Evaluación de modelos — 2026-09-25-tema-musica

4 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (12) | 20.0 s | 20.8 s | 20.0 s | 100% | 8.5 | 3.8 GB | no |

## Acierto por caso

| Modelo | tema_sistema_cece | pausar_musica | siguiente_tema | cancion_de |
|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% |
