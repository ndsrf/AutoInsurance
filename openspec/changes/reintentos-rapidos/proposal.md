# Reintentos rápidos de lecturas perdidas

## Why

Con Temporal saturado, una lectura de documento puede quedar asignada a un `worker-llm` que nunca la recibió, y lo
mismo pasa si el worker se cae a mitad. Temporal no se entera: espera los 200 segundos de plazo antes de repetirla, y
el Expediente tarda más de tres minutos. El manual lo declara como límite («Reintentos lentos»).

## What Changes

- Mientras lee un documento, también mientras espera al modelo, el Agente de extracción envía a Temporal una señal
  de vida (heartbeat) cada 5 segundos.
- Si Temporal pasa 30 segundos sin recibir ninguna, da la lectura por perdida y la repite. Es un valor de partida: se
  ajusta midiendo.
- El plazo total de 200 segundos y el máximo de tres intentos no cambian. Una lectura lenta que sigue dando señales
  no se repite.
- Si un intento dado por perdido sigue vivo, se cancela en cuanto intenta dar la siguiente señal.
- `make load` cuenta las lecturas repetidas y falla si un Expediente acaba en la Cola humana porque su lectura se
  perdió tres veces.

Es un delta sobre `agent-governance`. No hay funcionalidad nueva ni sección nueva en `docs/feature-map.md`.

## Decisiones de diseño

- **El worker también se configura.** El SDK agrupa las señales y por defecto las manda al 80 % del aviso: con 30
  segundos, una cada 24, y un retraso de 6 bastaría para repetir una lectura que iba bien. `worker-llm` fija
  `max_heartbeat_throttle_interval` en 5 segundos.
- **La señal indica que el proceso vive, no que el modelo avanza.** Un modelo colgado lo siguen cortando el límite de
  90 segundos por llamada y el plazo de 200.
- **Sin Versión de workflow nueva.** `heartbeat_timeout` es una opción de la activity y no cambia los comandos del
  historial. Por eso también sirve a los Expedientes abiertos cuya lectura no ha empezado.
- **Solo `extract_document`.** Las demás activities tienen un plazo de 20 segundos, menor que el aviso.

## Riesgos

- **Aviso demasiado corto.** Con mucha carga repetiría lecturas que iban bien y, con un modelo real, se pagarían dos
  veces. El presupuesto de tokens no cuenta un intento cancelado antes de anotar su gasto; hoy ya ocurre con un
  intento que agota el plazo.
- **Los intentos se gastan antes.** Tres pérdidas seguidas llevan el Expediente a la Cola humana en unos 90 segundos, en
  vez de en diez minutos. Si la medición lo muestra, se alarga el aviso; no se sube el número de intentos sin preguntar.

## Fuera de alcance

- Procesar más Expedientes por minuto: esto solo evita esperas sueltas.
- Evitar que Temporal pierda la entrega.
- Reanudar una lectura a medias: se repite entera.

## Comprobado antes de proponer

En un prototipo desechable, con el SDK 1.38.0 y el servidor 1.33.0 de los tests:

- Una tarea recogida y nunca contestada se repitió en 7 segundos, con un aviso de 5. Una lectura de 13 segundos con
  señales terminó al primer intento.
- Los historiales grabados de las versiones 1 y 2 se repiten sin divergencias con `heartbeat_timeout` añadido.

No está medido con carga ni con un proveedor real.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier pidió la especificación tras leer el enfoque, pero no ha
confirmado expresamente:

1. Las cifras: aviso de 30 segundos y señal cada 5.
2. Que se mantengan tres intentos aunque ahora se agoten antes.
3. Que no haga falta una Versión de workflow nueva, aunque AGENTS.md la pida para cambios de comportamiento.

## Impact

`activities/llm.py`, `workflows/base.py`, `worker.py`, `scripts/load.py`, tests, manual y glosario. Sin
cambios en pantallas, base de datos ni prompts.
