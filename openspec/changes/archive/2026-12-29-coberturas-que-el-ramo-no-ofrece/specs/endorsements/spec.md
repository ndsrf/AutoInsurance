# Delta: Suplementos

## ADDED Requirements

### Requirement: Solo coberturas que ofrece el ramo

Un Suplemento que pide una cobertura que el ramo de la póliza no ofrece DEBE (SHALL) pasar a la Cola humana con ese motivo, y el sistema NO DEBE (SHALL NOT) añadirla
a la póliza. Una póliza conserva las coberturas que ya tenía.

#### Scenario: Una cobertura que no existe

- **GIVEN** una póliza de Property o de Life, con reglas fijadas o anterior a ellas
- **WHEN** pide añadir Terremoto
- **THEN** espera a una persona con el motivo «El ramo no tiene la cobertura Terremoto»

Prueba: `backend/tests/test_company_rules.py::test_a_coverage_that_the_line_does_not_offer_needs_a_person`

#### Scenario: Escrita de otra forma

- **GIVEN** una póliza de Property que conserva una cobertura que el ramo ya no ofrece
- **WHEN** pide añadir «robo»
- **THEN** se aprueba sola, se añade como Robo y conserva las que tenía

Prueba: `backend/tests/test_company_rules.py::test_a_coverage_of_the_line_is_added_however_it_is_written`
