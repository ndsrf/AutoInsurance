# ADR 002: Temporal como columna vertebral

## Estado

Aceptada.

## Contexto

Los procesos duran desde segundos hasta días: esperan firmas, personas o fondos, y llaman a sistemas que fallan. No se puede perder un Expediente ni repetir un pago.

## Decisión

Cada Expediente es un workflow de Temporal. Hay siete clases de workflow, cinco namespaces (`uw-property`, `uw-life`, `uw-ramos`, `claims`, `finance-prod`) y un pool de workers por tipo de trabajo, cada uno con sus credenciales. Las decisiones humanas son updates validados dentro del workflow. Como un child workflow no puede cruzar namespaces, siniestros lanza el pago con una activity y un `workflow_id` determinista (`payout-<siniestro>`). Las escrituras externas llevan Clave de idempotencia.

## Consecuencias

- Los reintentos, temporizadores y esperas sobreviven a reinicios.
- El portal no lee Temporal: lee una proyección en PostgreSQL que escriben las activities.
- El código de workflow debe ser determinista y cambiar su comportamiento exige una versión nueva ([ADR 005](005-versiones-de-workflow.md)).
- La conciliación usa `continue_as_new` para no acumular historial.
