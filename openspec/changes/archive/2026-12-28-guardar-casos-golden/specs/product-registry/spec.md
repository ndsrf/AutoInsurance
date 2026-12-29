## ADDED Requirements

### Requirement: Los casos guardados también evalúan el producto

La evaluación de un borrador de producto DEBE (SHALL) incluir los casos guardados de su ramo y repetirse si se guarda otro
después.

#### Scenario: Tarifa con un caso guardado que se aprueba solo

- **GIVEN** un caso guardado de Property que debía ver una persona
- **WHEN** se evalúa un borrador con el que se aprueba solo
- **THEN** no se supera

Prueba: `backend/tests/test_golden.py::test_a_saved_case_blocks_a_draft_that_approves_it`
