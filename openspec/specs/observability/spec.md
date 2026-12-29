# Especificación: Observabilidad

**Personas:** [Gobierno IA](../../../docs/personas.md#ai_governance), [Superusuario](../../../docs/personas.md#superuser), [Operación de la plataforma](../../../docs/personas.md#operator)

## Purpose

Poder reconstruir qué pasó en cada llamada al modelo y por dónde pasó cada petición.

## Requirements

### Requirement: Traza de cada llamada al modelo

El sistema DEBE (SHALL) guardar, cifrado con la clave del Expediente, lo enviado al modelo y lo que contestó en cada llamada, también en las fallidas. Solo lo leen Gobierno IA y el superusuario, y queda anotado.

#### Scenario: Falla el primer proveedor

- **GIVEN** un proveedor caído y un respaldo
- **WHEN** se extrae un documento
- **THEN** quedan las dos llamadas, sin datos personales en lo enviado

Prueba: `backend/tests/test_controls.py::test_every_model_call_leaves_a_redacted_trace_even_when_it_fails`

### Requirement: Trazas OpenTelemetry

Con un colector configurado, cada servicio y worker DEBE (SHALL) enviar sus trazas con su propio nombre y sin el texto de los documentos.

#### Scenario: Nombre del servicio

- **GIVEN** el proceso del gateway
- **WHEN** arranca las trazas
- **THEN** se llama gateway

Prueba: `backend/tests/test_controls.py::test_traces_are_named_after_the_process`
