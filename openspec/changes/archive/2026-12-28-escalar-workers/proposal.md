# Escalar los workers con más carga

## Why

`docker compose up --scale` ya reparte el trabajo entre varias copias de un worker, pero nadie lo había medido.
Con 120 Expedientes enviados a la vez aparecen cuatro fallos:

- `worker-core` también archiva. Con cuatro copias, 115 de 553 historiales se guardaron más de una vez en el
  bucket WORM, donde no se pueden borrar.
- Con cuatro copias de `worker-core` y de `worker-llm` y dos de `worker-finance` se agotan las 100 conexiones de
  PostgreSQL y fallan envíos.
- Con 24 envíos simultáneos el gateway se bloquea y no entra ninguno. Cada envío retiene una conexión mientras
  espera otra, y el pool tiene diez.
- PDFium no admite hilos. Dos lecturas a la vez tumban `worker-llm`, y sus Expedientes esperan más de tres minutos
  al reintento.

## What Changes

- El archivado sale de `worker-core` a un contenedor `archiver`, sin claves. Varias copias se reparten el trabajo
  con un bloqueo por Expediente en PostgreSQL.
- Cada proceso tiene un máximo fijo de conexiones, `DB_POOL_SIZE`: 5 por copia de worker y 10 en el resto.
  PostgreSQL admite 300.
- El gateway limita los envíos simultáneos a los que caben en su pool; el resto espera su turno.
- Las lecturas de PDF de un mismo proceso van de una en una.
- `make load` envía muchos Expedientes a la vez, mide y comprueba que no se repiten pagos ni archivos.
- El README explica cómo ampliar, qué ampliar y hasta dónde llega.

## Fuera de alcance

- Kubernetes y el escalado automático.
- Un pooler de conexiones como PgBouncer.
- Heartbeats en las activities. Con Temporal saturado, una lectura puede quedar asignada a un worker que nunca la
  recibió, y se reintenta a los 200 segundos.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier pidió separar el archivado, ajustar las conexiones y
medir con carga. No ha confirmado las cifras (5, 10 y 300) ni los dos arreglos que destapó la medición: el bloqueo
del gateway y la lectura de PDF.

## Impact

`archiver.py`, `worker.py`, `db.py`, `config.py`, gateway, lector de PDF, `docker-compose.yml`, `Makefile`, un
script de carga, tests y documentación. No cambia ningún workflow, así que no hay Versión de workflow nueva.
