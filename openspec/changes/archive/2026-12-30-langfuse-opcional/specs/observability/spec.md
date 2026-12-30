## ADDED Requirements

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
