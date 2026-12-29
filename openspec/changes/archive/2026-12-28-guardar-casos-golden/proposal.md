# Guardar en el Golden Dataset los casos raros que ve suscripción sénior

## Why

El Golden Dataset solo crece si alguien edita el código. Cuando suscripción sénior ve un Expediente raro, lo más que puede
hacer es anotar una discrepancia de QA, y solo si el Expediente cayó en la muestra. El caso no llega a probar nada.

## What Changes

- **Botón «Guardar en el Golden Dataset»** en cualquier Expediente de Property o Life con PDF, y comandos `guardar-caso`,
  `casos-guardados` y `retirar-caso`.
- **La persona fija el resultado esperado**: la decisión, que no viene elegida, y los datos correctos.
- **Se guarda solo texto anonimizado**, después de que la persona lo vea entero. También se anonimizan el título y los datos.
- **El Golden Dataset pasa a ser la suma** de los casos del código y los guardados, para agentes y para producto.
- **Retirar un caso** lo borra. Solo puede suscripción sénior, con un motivo.
- Migración Alembic `0005`. Sin versión de workflow nueva.

Son deltas sobre funcionalidades que ya existen. No hay sección nueva en el mapa.

## Decisiones de diseño

- **Se guarda el texto, no el PDF.** El PDF lleva firmas, imágenes y metadatos que no se pueden limpiar con garantías. Las
  citas no se guardan: se vuelven a sacar del texto anonimizado.
- **Datos ficticios del mismo tipo, no tachones.** Un NIF tachado no se leería como NIF y el caso fallaría siempre.
- **Ante la duda se oculta de más, y una persona revisa.** Ninguna regla reconoce todos los nombres. El servidor solo guarda
  el texto exacto que se enseñó.
- **Comprobaciones internas congeladas.** La dirección verdadera no se guarda, así que se guarda lo que respondieron
  geolocalización, Catastro y siniestralidad, sin la dirección.
- **El caso no apunta al Expediente.** La auditoría del Expediente dice que se guardó un caso, no cuál.
- **Un caso guardado cuenta como los demás.** Una sola aprobación indebida bloquea. Los casos del código deben superar los
  mínimos también por sí solos: guardar muchos casos fáciles no tapa un fallo suyo.
- **Solo frena a su agente.** Un caso de Property no impide promocionar una versión de siniestros.
- **Quien promociona no quita casos.** Gobierno IA los ve, pero no los guarda ni los retira.

## Fuera de alcance

- Suplementos, siniestros, pagos y primas: la evaluación no sabe repetir un Suplemento y suscripción no ve los demás.
- Llevar un caso guardado al código. `make eval` y CI siguen usando solo los del código.
- Pedir al bróker los datos que faltan, que va en otro cambio.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier pidió el botón, la anonimización y la suma de los dos orígenes el
2026-12-28. No ha confirmado expresamente:

1. Que baste una persona para guardar o retirar un caso.
2. Que se conserven edad, profesión, antecedentes, capital y año de las fechas, que las reglas necesitan.

Sí ha confirmado que un caso que la versión activa ya falla bloquee las versiones siguientes, y las tarifas del ramo, hasta
que se corrija o se retire.

## Impact

Evaluación de agentes y de producto (`backend/aip/evals/runner.py`, autorizado por la petición de sumar los casos
guardados; mínimos sin cambios), gateway, base de datos, CLI, portal, pruebas y documentación.
