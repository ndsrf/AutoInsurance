# Delta: Suscripción

## MODIFIED Requirements

### Requirement: Investigar una actividad que la tarifa no reconoce

En los Ramos que lo indican, como Property, si la actividad se ha leído con confianza y la tarifa no la reconoce, el workflow DEBE (SHALL) dejar que la Investigación elija
Consultas antes de decidir. NO DEBE (SHALL NOT) investigar si la actividad es conocida, si faltan datos o si el Expediente se va a rechazar.

#### Scenario: Actividad conocida

- **GIVEN** una solicitud de oficinas
- **WHEN** se evalúa
- **THEN** no se hace ninguna Consulta

Prueba: `backend/tests/test_research.py::test_a_known_activity_is_not_researched`

#### Scenario: No serviría de nada

- **GIVEN** una actividad excluida, una zona sin cobertura o un dato de la tarifa sin rellenar
- **WHEN** se evalúa
- **THEN** no se investiga

Prueba: `backend/tests/test_research.py::test_no_research_when_it_would_not_help`

#### Scenario: Se corrige la actividad

- **GIVEN** un Expediente investigado
- **WHEN** una persona corrige la suma y después la actividad
- **THEN** solo se investiga de nuevo al cambiar la actividad

Prueba: `backend/tests/test_research.py::test_research_is_repeated_only_if_its_data_change`

#### Scenario: Qué se puede investigar

- **GIVEN** un Ramo que quiere investigar un campo que no es de texto
- **WHEN** se comprueba su definición
- **THEN** se rechaza

Prueba: `backend/tests/test_old_rules.py::test_only_a_text_field_is_researched`

## ADDED Requirements

### Requirement: Un Expediente empezado antes termina igual

Un Expediente abierto cuando Property y Life tenían su propio workflow DEBE (SHALL) terminar en él y con sus reglas.

#### Scenario: Respuestas ya recibidas

- **GIVEN** un Expediente de Life que ya consultó la tabla actuarial
- **WHEN** se recalcula
- **THEN** da la misma prima y la misma decisión que uno de ahora

Prueba: `backend/tests/test_old_rules.py::test_the_old_answers_of_an_open_case_are_understood`
