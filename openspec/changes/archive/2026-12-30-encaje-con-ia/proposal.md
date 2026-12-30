# Las palabras de las reglas las entiende la IA

## Why

Las reglas de cada compañía nombran actividades, cubiertas, tipos de daño y coberturas, y el código las buscaba letra a letra en lo que escribe el bróker. «Venta de petardos» no era pirotecnia y podía aprobarse sola.
«Suministros de minería, excepto explosivos» se rechazaba por nombrar lo que niega.

Javier pidió revisar todos los sitios donde se interpretan textos con patrones y usar IA, salvo con datos estructurados. El cambio `lenguaje-con-ia` dejó las reglas para este segundo cambio, porque mueve decisiones y primas.

## What Changes

- Un agente nuevo, **Encaje**, dice qué palabras de la lista cerrada de la compañía describen cada texto. Tiene su prompt, versión, modelo, Kill Switch y Golden Dataset.
- El código decide con ese significado y con lo que está escrito. Si las dos lecturas dan lo mismo, el expediente sigue solo. Si cambian algo, o el agente no responde, decide una persona, que ve el motivo.
- Se aplica a la suscripción de cualquier ramo, a la causa de un siniestro y a la cobertura que pide un Suplemento.
- El Golden Dataset de decisión tiene dos casos más: una actividad excluida dicha con otras palabras y otra nombrada para negarla.

## Límites

- La evaluación usa la IA simulada. Prueba el recorrido y los controles, no el acierto de un modelo.
- Si las dos lecturas se equivocan igual, nadie lo ve.
- Los casos de prueba escritos en las reglas comparan solo las palabras.

## Supuestos sin confirmar

1. Cuando las dos lecturas no coinciden decide siempre una persona, aunque el agente esté en lo cierto.
2. Si el agente está en pausa, los expedientes con textos sin reconocer van a la cola en vez de volver a las letras.

## Impact

Reglas, workflows de suscripción, siniestros y Suplementos, Gobierno IA, CLI, evaluaciones y documentación. Versión 14 de workflow: los expedientes abiertos siguen con las palabras. Sin migración. El agente se crea con `make up`.
