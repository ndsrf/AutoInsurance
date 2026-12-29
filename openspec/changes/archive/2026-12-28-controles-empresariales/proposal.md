# Controles empresariales

## Why

Javier pidió comprobar una lista de lo que debe cumplir un software empresarial y la paridad con CalculatorApp, y
después implementar lo que faltaba.

## What Changes

- Cuatro ojos al promocionar agentes y tarifas y al reactivar un agente.
- Auditoría encadenada, sin cambios ni borrados, copiada a WORM, y un usuario de base de datos sin permiso sobre ella.
- Nombres y domicilios rotulados ocultos al modelo, y descifrado solo en el namespace del Expediente.
- Traza cifrada de cada llamada al modelo y OpenTelemetry con Jaeger.
- Alertas con una sola por situación (especificación `alerting`).
- Modelo por borrador, resumen de Shadow y presupuesto que limita también la respuesta.
- Copia de seguridad y restauración en frío.
- Cuatro fallos hallados con tests basados en modelo (versión de workflow 6).

## Fuera de alcance

Autorización en Temporal, un token del KMS por servicio, aplicar `tool_allowlist`, Shadow de prompt o modelo,
comprobación de tipos de Python y pruebas unitarias del portal.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado estos puntos:

1. Cuatro ojos también al promocionar tarifas y al reactivar un agente.
2. Dos usuarios de demo nuevos, `marta.senior` y `nuria.gov`.
3. Con el lector simulado no se puede promocionar un cambio de prompt ni de modelo.
4. Umbrales de alerta: 10 revisiones, recordatorio a las 4 horas, vaivén de 1 hora.
5. La auditoría se copia en tramos de 500 entradas.

## Impact

Workflows (versión 6), migraciones `0006` a `0008`, gateway, workers, portal, CLI, Compose, CI (`make audit`) y documentación.
