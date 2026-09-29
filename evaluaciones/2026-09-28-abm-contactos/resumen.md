# Evaluación de modelos — 2026-09-28-abm-contactos

11 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 91% (33) | 29.5 s | 67.1 s | 29.5 s | 100% | 8.5 | 3.8 GB | no |

## Acierto por caso

| Modelo | tengo_contacto | buscar_contacto | guardar_contacto | agendar_google | agendar_con_mail | cambiar_numero | sumar_mail | sacar_telefono | renombrar_contacto | borrar_google | borrar_dos_anas |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 0% |
