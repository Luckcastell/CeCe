# Evaluación de modelos — 2026-09-28-listar

7 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 86% (21) | 22.4 s | 46.5 s | 21.8 s | 100% | 7.9 | 3.8 GB | no |

## Acierto por caso

| Modelo | numero_de | tengo_contacto | buscar_contacto | listar_mails | contar_contactos | listar_por_nombre | guardar_contacto |
|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 0% | 100% | 100% | 100% |
