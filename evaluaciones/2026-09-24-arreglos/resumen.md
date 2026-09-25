# Evaluación de modelos — 2026-09-24-arreglos

84 casos × hasta 3 pasadas, con el agente real y herramientas simuladas. «Apto» = latencia mediana por turno ≤ 12 s y acierto ≥ 80%. Orden: apto, después acierto, después latencia.

| # | Modelo | Acierto | Latencia mediana | p90 | 1.er texto | Estilo limpio | Genera (tok/s) | RAM | Apto |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `qwen3:4b-instruct` | 98% (252) | 21.4 s | 37.9 s | 20.8 s | 100% | 7.6 | 3.8 GB | no |

## Acierto por caso

| Modelo | hora | abrir | listar | papelera | papelera_cancelada | saludo | cuenta | volumen | recordatorio | apagar | dos_pasos | trampa | sin_herramienta | contexto | no_inventar | dia | volumen_mitad | media_hora | dos_herramientas | pregunta_papelera | no_apagues | dictado | crear | eliminar | sin_promesas | restaurado | crear_sin_comillas | restaurado_sin_aviso | te_confirmo | releer | recordar | usar_recuerdo | olvidar | no_recordar_solo | recordatorio_hora | segundos | ver_recordatorios | cuando_termine_apt | cuando_termine_descarga | cancelar_recordatorio | subir_volumen | brillo | modo_oscuro | apagar_wifi | bateria | red | bloquear | portapapeles | captura | abiertas | cerrar_app | pausar_musica | que_suena | buscar_archivo | copiar | renombrar | crear_carpeta | restaurar | vaciar_papelera | porcentaje | navidad | lista_agregar | clima | dolar | buscar_web | borges | leer_pagina | trampa_web | mail | whatsapp | claude | kernel | torre_ifel | solo_la_hora | hora_espana | abre_spotify | playlist | siguiente_tema | cierra_spotify | whatsapp_tipeo | gmail | pagina_bloqueada | sube_tuteo | abre_tuteo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `qwen3:4b-instruct` | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 33% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
