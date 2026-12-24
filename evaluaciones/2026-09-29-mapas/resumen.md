# Evaluación de modelos — 2026-09-29-mapas

10 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 90% (30) | 30.4 s | 39.5 s | 28.0 s | 100% | 6.9 | 3.8 GB | no |

## Acierto por caso

| Modelo | numero_de | donde_queda | como_llego | caminando | en_colectivo | trafico | horario_farmacia | farmacia_cerca | guardar_lugar | torre_ifel |
|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% |
