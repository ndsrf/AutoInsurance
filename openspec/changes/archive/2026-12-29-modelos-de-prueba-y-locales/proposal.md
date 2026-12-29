# Modelos simulados con defectos, modelos locales y modo de pruebas

## Why

Javier quiere poder poner un modelo distinto en cada acción y tener varios modelos simulados para jugar. Hoy hay uno solo, que acierta siempre, y no se puede ver qué control detiene
cada fallo ni probar una IA de verdad sin clave.

## What Changes

1. Proveedor **Simulado** con siete modelos: `perfecto`, `inseguro`, `descuidado`, `inventor`, `obediente`, `lento` y `caido`.
2. **Modo de pruebas** de la demo, para usar uno de ellos, o uno local, en lugar de la versión activa sin pasar por el Golden Dataset. Con aviso en todas las pantallas.
3. Proveedor **Ollama**, con `make ollama` para arrancarlo.
4. «Probar otro modelo» en Gobierno IA y `./seguros modelos`.

## Decisiones de diseño

En el [ADR 019](../../../../docs/adr/019-modelos-de-prueba-y-locales.md).

## Fuera de alcance

- Elegir la reserva desde el portal.
- Un agente de Interpretación distinto para cada Ramo configurable.

## Supuestos sin confirmar

Javier aceptó los modelos simulados, el modo de pruebas con aviso y Ollama. No ha confirmado:

1. Que el modo de pruebas venga apagado y se encienda al arrancar.
2. Que una prueba no pida 4 ojos.
3. Que un modelo local no tenga reserva.

## Impact

Cliente de IA, registro de agentes, Gobierno IA, portal, CLI, Docker Compose y documentación. Sin migración ni versión de workflow.
