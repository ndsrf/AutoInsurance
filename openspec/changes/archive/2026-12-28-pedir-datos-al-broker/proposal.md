# Pedir al bróker los datos que faltan

## Why

«Un dato que falta se pide, no se supone», pero hoy solo bloquea la aprobación. «Pedir información» deja un aviso y el
Expediente sigue en la cola. Si el bróker contesta, su correo abre un Expediente nuevo. Además, un dato ausente y uno que
está en el PDF pero no se ha entendido se ven igual, así que se le podría pedir algo que ya había enviado.

## What Changes

- **Tres formas de faltar.** Cada dato vacío dice si no aparece, si el documento lo deja sin contestar o si hay indicios de
  que está y no se ha entendido. Los indicios los busca el código, aparte de lo que diga el modelo.
- **Una sola petición con todo.** El sistema prepara el texto con los datos que faltan y la referencia del Expediente.
- **Sale sola o la revisa una persona.** En Property y Life sale sola si lo único pendiente son datos que no están. Con
  indicios de que el dato está, o con cualquier otra duda, decide antes una persona. En los demás tipos, siempre una persona.
- **Espera con fecha límite.** El Expediente pasa a `WAITING_BROKER` y sale de la Cola humana. A los 5 días vuelve.
- **La respuesta vuelve al mismo Expediente.** Un correo de ese bróker con la referencia se une a él, con texto, con la
  solicitud completa o con ambos. También por SFTP, con la referencia en el nombre, y por la API de documentos.
- **Una persona confirma.** Tras una respuesta nunca se decide sin intervención. Si contradice un dato fiable, hay que elegir
  cuál vale antes de aprobar.
- **Los datos que faltan, junto a la decisión,** para escribirlos o pedirlos sin buscar «Corregir datos».
- Versión de workflow 5. Cuatro casos nuevos del Golden Dataset y dos escenarios con su PDF.

Pedido por Javier el 2026-12-28. Son deltas de funcionalidades que ya están en el mapa.

## Decisiones de diseño

- **El bróker no tiene usuario ni formulario.** Sigue usando su correo. Otro portal sería otra puerta a datos de salud.
- **El texto del correo se guarda como un PDF más,** cifrado. Así lleva página y cita, y nada nuevo que proteger.
- **No se mezclan versiones en silencio.** La respuesta rellena lo vacío y aclara lo dudoso; no pisa un dato fiable.
- **Una sola petición automática por Expediente.** Si la respuesta no basta, la siguiente la decide una persona.
- **Con el Kill Switch activado no sale ninguna petición automática.**
- **Sin migración.** Petición y respuestas viven en los datos del Expediente, que el Crypto-shredding ya limpia.

## Fuera de alcance

- Un buzón de correo real, recordatorios y el botón para guardar casos raros en el Golden Dataset, que va en otro cambio.
- Unir una respuesta que no lleva la referencia: abre un Expediente nuevo, como hasta ahora.
- Buscar el dato en otros Expedientes o pólizas del mismo cliente. Solo se mira en los documentos de este.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado expresamente:

1. Que «automáticamente» signifique sin revisión cuando solo faltan datos.
2. Los 5 días naturales de plazo (`broker_wait_seconds`, por agente).
3. Que la petición automática salga aunque el PDF se haya leído con IA, si lo único que no encaja son esos datos.
4. Que una persona confirme siempre la respuesta, también si llega una solicitud completa en un Formato conocido.

## Impact

Lectura, reglas, workflows (una rama nueva), gateway, simulador, CLI, portal, tests y documentación. `evals/runner.py` comprueba
además qué se pediría y bloquea una petición innecesaria: los umbrales que había no cambian.
