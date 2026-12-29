# Investigar las actividades que la tarifa no reconoce

## Why

Cuando la tarifa no reconoce la actividad, Property aplica la tasa de «sin clasificar» y puede aprobar sin saber a qué se
dedica la empresa. Qué hay que mirar entonces no se sabe de antemano. Además, `tool_allowlist` se guarda pero no se aplica.

## What Changes

- **Investigación**: un agente nuevo elige, una a una, qué consultar: registro mercantil, catálogo de actividades, ficha CNAE y
  última inspección. Las fuentes son simuladas.
- **Lista cerrada**: el workflow solo hace las Consultas que permite la versión del agente, y pone él los datos del cliente.
- **Máximos** de Consultas, tokens y tiempo. Si se agotan, decide una persona.
- **Las reglas concluyen**: solo hay clase de tarifa si dos fuentes coinciden. El agente no pone precio.
- **BREAKING**: una actividad sin clasificar ya no se aprueba sola. Es la Versión de workflow 8.
- El portal y `./seguros` enseñan qué se consultó, por qué y qué contestó cada fuente.
- Sin migración: el agente nuevo se da de alta al arrancar.

Son deltas sobre funcionalidades que ya existen. No hay sección nueva en el mapa.

## Decisiones de diseño

Están en el [ADR 011](../../../../docs/adr/011-investigacion-con-lista-cerrada.md).

## Fuera de alcance

- Investigar en Life, Suplementos y siniestros.
- Casos de este agente en el Golden Dataset. Sin ellos no se puede promocionar una versión nueva.
- Cambiar la lista de Consultas desde el portal.
- Medir cómo elige un modelo real: hace falta una clave.

## Supuestos sin confirmar

Javier aceptó el 2026-12-29 el bucle dentro del workflow, la lista cerrada, los máximos y que el precio lo pongan las reglas. No
se ha hecho la entrevista de `grill-with-docs`. No ha confirmado expresamente:

1. Que una actividad sin clasificar vaya siempre a una persona, en vez de aprobarse con la tasa de «sin clasificar».
2. Que baste con que coincidan el registro mercantil y el catálogo para aprobar sin intervención.
3. Los máximos: 8 Consultas, 20.000 tokens y 5 minutos.
4. Que la Investigación sea un agente propio, que puede pausar suscripción sénior.

## Impact

Reglas, workflow de Property, activities, agente, API de evaluación simulada, portal, CLI, pruebas y documentación. No cambian los evals.
