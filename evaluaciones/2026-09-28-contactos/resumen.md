# Evaluación de modelos — 2026-09-28-contactos

13 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 92% (39) | 22.3 s | 33.3 s | 22.3 s | 92% | 7.4 | 3.8 GB | no |

## Acierto por caso

| Modelo | mail | mail_contacto | mail_borrador | mail_dos_anas | whatsapp_google | whatsapp_dos_anas | numero_de | mail_sin_direccion | whatsapp | whatsapp_tipeo | gmail | guardar_contacto | whatsapp_contacto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
