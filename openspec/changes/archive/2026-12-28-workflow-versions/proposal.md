# Versiones de workflow

## Why

Un Expediente puede esperar días a una persona o a unos fondos. Temporal reconstruye su estado repitiendo el
historial con el código actual, así que cambiar un workflow con Expedientes abiertos puede romper su replay. Hoy
`docs/non-goals.md` y el ADR 002 lo declaran como límite.

## What Changes

- Cada Expediente tiene una versión de workflow entera, fijada al arrancar y conservada hasta que se cierra,
  también a través de `continue_as_new`. Una sola imagen de worker lleva todas las versiones admitidas
  (`workflow.patched`, [ADR 005](../../../../docs/adr/005-versiones-de-workflow.md)).
- La versión 1 es el comportamiento actual, comando a comando. La versión 2 añade el search attribute
  `WorkflowVersion` y anota la versión en el Expediente.
- La versión se ve en `./seguros ver`, en `./seguros versiones` y en el portal junto a la versión del agente.
- Historiales reales de la versión 1, grabados antes de tocar el código, se repiten en los tests.
- Una instalación ya arrancada se actualiza con `make up`, sin `make reset`.

## Fuera de alcance

- Temporal Worker Versioning (un contenedor por build).
- Elegir la versión de un Expediente nuevo, o migrar uno abierto a otra versión.
- Volver a la imagen anterior con Expedientes de la versión 2 abiertos: el código antiguo no sabe repetirlos.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`: las decisiones venían dadas en el encargo. Javier no ha
confirmado estos puntos:

1. Una ejecución continuada con `continue_as_new` por el código anterior, sin versión en su entrada, es versión 1.
2. El pago de un siniestro es un Expediente propio: arranca en la versión actual, no en la del siniestro.
3. El recuento de Expedientes abiertos por versión sale de la proyección en PostgreSQL, no de Temporal.
4. La versión de workflow se muestra junto a la versión del agente; no hay pantalla nueva.

## Impact

Workflows, proyección del Expediente (migración Alembic `0002`), bootstrap (un search attribute), gateway, CLI,
portal, tests y documentación.
