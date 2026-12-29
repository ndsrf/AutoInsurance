## ADDED Requirements

### Requirement: Los casos guardados cuentan en la evaluación

La evaluación de una versión DEBE (SHALL) sumar a los casos del código los guardados de ese agente, con los mismos mínimos. Los
casos del código DEBEN (SHALL) superar los mínimos también por sí solos.

#### Scenario: La suma de los dos orígenes

- **GIVEN** dos casos guardados que la versión activa acierta
- **WHEN** se evalúa
- **THEN** el informe los cuenta además de los del código y se supera

Prueba: `backend/tests/test_golden.py::test_saved_cases_add_to_the_ones_in_the_code`

#### Scenario: Un caso guardado bloquea

- **GIVEN** un caso guardado que debía ver una persona
- **WHEN** se evalúa una versión que lo aprueba sola
- **THEN** no se supera

Prueba: `backend/tests/test_golden.py::test_a_saved_case_blocks_a_draft_that_approves_it`

#### Scenario: Muchos casos fáciles

- **GIVEN** cuarenta casos guardados fáciles y un borrador que falla los del código
- **WHEN** se evalúa
- **THEN** no se supera, aunque la media llegue al mínimo

Prueba: `backend/tests/test_golden.py::test_saved_cases_do_not_hide_a_failure_of_the_ones_in_the_code`

#### Scenario: Un dato que ya venía en el documento

- **GIVEN** un caso guardado con un dato que la persona ha confirmado en el texto
- **WHEN** se evalúa una versión que se lo pediría al bróker
- **THEN** cuenta como petición innecesaria y no se supera

Prueba: `backend/tests/test_golden.py::test_asking_for_what_a_saved_case_already_says_blocks`

### Requirement: Evaluación al día

Una versión evaluada antes de guardarse un caso de su agente NO DEBE (SHALL NOT) promocionarse ni pasar a Shadow sin evaluarse
de nuevo.

#### Scenario: Caso posterior a la evaluación

- **GIVEN** una evaluación superada y un caso guardado después
- **WHEN** se intenta promocionar
- **THEN** se bloquea y se nombra el caso

Prueba: `backend/tests/test_golden.py::test_an_old_evaluation_does_not_cover_a_new_case`
