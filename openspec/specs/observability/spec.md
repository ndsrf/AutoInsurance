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

### Requirement: Llamada repetible

Cada traza DEBE (SHALL) llevar esquema, límites y huella del código, y Gobierno IA DEBE (SHALL) poder reenviarla y comparar la respuesta sin cambiar el Expediente.

#### Scenario: Repetir una llamada

- **GIVEN** una llamada guardada
- **WHEN** se reenvía
- **THEN** va el mismo texto al mismo modelo

Prueba: `backend/tests/test_traces.py::test_repeating_a_call_sends_the_same_text_to_the_same_model`

### Requirement: Caducidad de las trazas sin Expediente

Las llamadas que no acaban en un Expediente DEBEN (SHALL) guardar su traza cifrada con una clave que se destruye a los 30 días.

#### Scenario: Plazo cumplido

- **GIVEN** una traza de hace 31 días
- **WHEN** pasa el archivador
- **THEN** su clave queda destruida

Prueba: `backend/tests/test_traces.py::test_traces_without_a_case_expire`

### Requirement: Copia opcional en Langfuse

Con `LANGFUSE_URL`, el sistema DEBE (SHALL) enviar a Langfuse una copia de cada llamada al modelo de un Expediente, con el texto ya redactado. El texto que puede llevar datos de salud y el que ve Privacidad NO DEBEN (SHALL NOT) copiarse. Sin esa variable no se envía nada, y un fallo de Langfuse no detiene ninguna lectura.

#### Scenario: Una lectura con Langfuse encendido

- **GIVEN** un siniestro que lee la IA
- **WHEN** se hacen sus llamadas
- **THEN** todas quedan en una sola traza, con marcadores en lugar de los datos personales

Prueba: `backend/tests/test_langfuse.py::test_a_case_is_one_trace_with_redacted_text`

#### Scenario: Una solicitud de Life

- **GIVEN** una solicitud con datos de salud
- **WHEN** se copian sus llamadas
- **THEN** llevan el modelo, los tokens y el tiempo, sin texto

Prueba: `backend/tests/test_langfuse.py::test_health_data_is_never_copied`

#### Scenario: Langfuse apagado

- **GIVEN** la configuración por defecto
- **WHEN** se lee un documento
- **THEN** no se envía nada

Prueba: `backend/tests/test_langfuse.py::test_without_langfuse_nothing_is_sent`

#### Scenario: Langfuse caído

- **GIVEN** un Langfuse que no contesta
- **WHEN** se lee un documento
- **THEN** la lectura termina igual

Prueba: `backend/tests/test_langfuse.py::test_a_langfuse_that_is_down_does_not_stop_a_reading`

### Requirement: Caducidad de las copias

Las copias DEBEN (SHALL) borrarse de Langfuse cuando la última llamada de su Expediente cumple 30 días.

#### Scenario: Plazo cumplido

- **GIVEN** un Expediente cuya última llamada es de hace 31 días
- **WHEN** pasa el archivador
- **THEN** pide a Langfuse que borre su traza

Prueba: `backend/tests/test_langfuse.py::test_copies_expire_and_erased_customers_are_checked_again`
