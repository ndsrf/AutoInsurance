## ADDED Requirements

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
