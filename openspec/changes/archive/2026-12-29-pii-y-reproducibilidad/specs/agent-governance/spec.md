## ADDED Requirements

### Requirement: Un texto tiene que estar en su cita

El sistema NO DEBE (SHALL NOT) dar por verificado un texto que no aparezca en la cita que lo acompaña.

#### Scenario: Antecedentes ocultados

- **GIVEN** un modelo que cita el renglón y responde «Ninguno»
- **WHEN** se evalúa con el Golden Dataset
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_controls.py::test_a_flawed_model_does_not_pass_the_golden_dataset`
