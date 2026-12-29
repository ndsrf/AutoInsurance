# Golden Dataset de Investigación

## Why

El agente de Investigación no tenía casos en el Golden Dataset, así que ninguna versión nueva suya se podía promocionar.

## What Changes

- **Once casos** ficticios, con lo que contesta cada fuente, la decisión esperada y las Consultas necesarias.
- **Evaluación propia**, que recorre el mismo bucle y las mismas reglas que el workflow. Usa los mínimos que ya había: 95 % de
  Consultas necesarias, 90 % de decisiones y ninguna aprobación indebida. Además, todos los casos deben terminar sin agotar un máximo.
- `make eval`, Gobierno IA y `make demo` la incluyen.
- Sin migración y sin Versión de workflow nueva: el bucle cambia de sitio, no de comportamiento.

Es un delta sobre una funcionalidad que ya existe.

## Autorización

Javier autorizó el 2026-12-29 añadir casos de este agente. Los casos, los mínimos y los evals que ya existían no cambian.

## Supuestos sin confirmar

1. Que saltarse una Consulta necesaria bloquee aunque el Expediente acabe igualmente en una persona.
2. Que se examine con la tarifa inicial, para que promocionar un producto no cambie el examen.

## Fuera de alcance

- Cambiar la lista de Consultas desde el portal.
- Medir un modelo real: hace falta una clave.
