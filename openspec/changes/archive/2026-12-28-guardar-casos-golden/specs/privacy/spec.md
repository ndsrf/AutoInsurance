## ADDED Requirements

### Requirement: Casos guardados sin datos personales

Antes de guardar un caso, el sistema DEBE (SHALL) sustituir en el texto del documento, el título y los datos esperados lo que
identifica a alguien: nombres, NIF, direcciones, contactos, cuentas, referencias y el día y mes de las fechas. NO DEBE (SHALL NOT)
guardar el PDF, las citas originales ni una referencia al Expediente o al cliente.

#### Scenario: El agente lo lee igual

- **GIVEN** solicitudes de Property y Life en cuatro maquetaciones, una escaneada
- **WHEN** se anonimizan
- **THEN** no queda el tomador, el NIF ni la dirección, y el Agente de extracción obtiene los mismos datos de riesgo

Prueba: `backend/tests/test_golden.py::test_an_anonymous_case_is_read_like_the_original`

#### Scenario: Texto libre

- **GIVEN** frases con familiares, médicos, hospitales, calles, teléfonos o fechas
- **WHEN** se anonimizan
- **THEN** lo que identifica a alguien no queda en el texto

Prueba: `backend/tests/test_golden.py::test_free_text_does_not_identify_anyone`

#### Scenario: Una palabra dudosa

- **GIVEN** un nombre al principio de una frase, que no se distingue de otra palabra
- **WHEN** se enseña la vista previa
- **THEN** se avisa de esa palabra y la persona puede ocultarla

Prueba: `backend/tests/test_golden.py::test_a_doubtful_word_is_reported_and_a_person_can_hide_it`

#### Scenario: Título y datos esperados

- **GIVEN** un título y unos antecedentes que nombran a personas
- **WHEN** se anonimizan
- **THEN** los nombres tampoco quedan ahí

Prueba: `backend/tests/test_golden.py::test_title_and_expected_values_are_anonymised_too`
