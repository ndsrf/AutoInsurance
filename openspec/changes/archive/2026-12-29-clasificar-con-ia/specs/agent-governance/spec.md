## ADDED Requirements

### Requirement: Golden Dataset de Clasificación

Una versión de la Clasificación DEBE (SHALL) examinarse tipo a tipo frente a la activa. NO DEBE (SHALL NOT) promocionarse si acierta menos que ella en algún tipo, aunque la
media mejore, si falla un solo documento médico o si no llega al acierto mínimo.

#### Scenario: Igual de buena

- **GIVEN** un borrador que acierta lo mismo que la versión activa
- **WHEN** se evalúa y lo promociona otra persona
- **THEN** pasa a ser la versión activa

Prueba: `backend/tests/test_classification.py::test_it_is_promoted_like_the_others`

#### Scenario: Peor en un tipo

- **GIVEN** un borrador que mejora en unos tipos y empeora en uno
- **WHEN** se evalúa
- **THEN** no supera la evaluación y se nombra ese tipo

Prueba: `backend/tests/test_classification.py::test_getting_better_elsewhere_does_not_make_up_for_a_worse_type`

#### Scenario: Un documento médico fallado

- **GIVEN** un borrador que falla un solo documento médico
- **WHEN** se evalúa
- **THEN** no supera la evaluación, aunque acierte más del 95 %

Prueba: `backend/tests/test_classification.py::test_one_medical_failure_blocks`

#### Scenario: Evaluación anterior a otra versión

- **GIVEN** un borrador evaluado antes de promocionar otra versión
- **WHEN** se intenta promocionar
- **THEN** se rechaza hasta evaluarlo de nuevo

Prueba: `backend/tests/test_classification.py::test_a_worse_version_or_an_old_evaluation_is_not_promoted`

#### Scenario: En CI

- **GIVEN** la versión inicial
- **WHEN** se ejecuta `make eval`
- **THEN** acierta los diez tipos del Golden Dataset

Prueba: `backend/tests/test_classification.py::test_the_active_version_passes_its_dataset`
