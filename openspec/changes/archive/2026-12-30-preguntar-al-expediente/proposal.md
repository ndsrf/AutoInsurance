# Preguntar a un Expediente

## Why

Quien recibe un Expediente tiene los motivos, los datos, las consultas, el Historial y los documentos en sitios distintos. Para saber por
qué le ha llegado o qué falta tiene que recorrerlos todos.

## What Changes

- Panel «Pregunta a la IA sobre este expediente» en suscripción y en Claims y Finanzas, con preguntas sugeridas según el estado y un
  campo libre. Cada frase lleva su cita, y la de un documento abre la página.
- Agente nuevo, Preguntas (`question-agent`), con su prompt, modelo, Kill Switch, presupuesto y un Golden Dataset de 32 preguntas.
- `POST /cases/{id}/questions` y `./seguros preguntar`.

Pedido por Javier el 2026-12-30. La funcionalidad no estaba en el mapa: su sección nueva, `case-questions`, se aprueba con el PR.

## Decisiones de diseño

Están en el [ADR 025](../../../../docs/adr/025-preguntar-al-expediente.md).

## Límites

- La IA simulada reconoce palabras de la pregunta y repite lo anotado. Demuestra el recorrido, los permisos, las citas y los controles. No
  demuestra que se entienda una pregunta cualquiera ni cuánto acierta un modelo real.
- Cada pregunta se contesta por separado: no recuerda la anterior.
- Lee hasta 40 páginas por Expediente. Lo que no cabe se nombra en la respuesta.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado:

1. Que también pueda preguntar el Superusuario, que no cambia nada con ello.
2. Que no se guarde un registro legible de lo preguntado. La traza va cifrada con la clave del Expediente.
3. Que una pregunta no recuerde la anterior.
4. El límite de 200.000 tokens por Expediente y día.

## Impact

Gateway, portal, CLI, evaluación, tests y documentación. Sin migración ni Versión de workflow.
