## ADDED Requirements

### Requirement: Una cobertura pedida con otro nombre

Si un Suplemento pide una cobertura con palabras que el ramo no usa y el Encaje reconoce una sola, el sistema DEBE (SHALL) proponer esa y esperar a una persona. NO DEBE (SHALL NOT) añadirla sin su confirmación.

#### Scenario: Rotura de lunas

- **GIVEN** un ramo con la cobertura Cristales
- **WHEN** se pide «Rotura de lunas»
- **THEN** se propone Cristales y el motivo dice que no está escrito así

Prueba: `backend/tests/test_fitting.py::test_a_cover_with_another_name_is_proposed`

#### Scenario: Espera

- **GIVEN** ese mismo Suplemento
- **WHEN** termina de evaluarse
- **THEN** queda en la Cola humana

Prueba: `backend/tests/test_fitting.py::test_an_endorsement_with_another_name_waits_for_a_person`
