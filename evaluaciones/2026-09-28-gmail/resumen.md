# Evaluación de modelos — 2026-09-28-gmail

8 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 100% (24) | 23.7 s | 30.3 s | 23.7 s | 96% | 8.0 | 3.8 GB | no |

## Acierto por caso

| Modelo | mail | mail_contacto | mail_borrador | mail_dos_anas | mail_sin_direccion | whatsapp | whatsapp_tipeo | gmail |
|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
