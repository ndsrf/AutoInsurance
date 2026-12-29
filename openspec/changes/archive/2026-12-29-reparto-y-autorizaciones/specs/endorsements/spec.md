## MODIFIED Requirements

### Requirement: Póliza vigente obligatoria

Un Suplemento sobre una póliza inexistente DEBE (SHALL) rechazarse. Si la póliza no está vigente, DEBE (SHALL) rechazarse en Property y quedar como propuesta de rechazo para una persona en Life.

#### Scenario: Sin póliza en vigor

- **GIVEN** una póliza que no existe, o una de Property que no está firmada y vigente
- **WHEN** se evalúa
- **THEN** la decisión es rechazo automático

Prueba: `backend/tests/test_rules.py::test_endorsement_routes`

#### Scenario: Póliza de Life sin vigencia

- **GIVEN** una póliza de Life que no está firmada y vigente
- **WHEN** llega un Suplemento
- **THEN** espera a una persona con el motivo «Propuesta de rechazo» y no se puede aprobar

Prueba: `backend/tests/test_authority.py::test_an_endorsement_of_life_is_never_rejected_without_a_person`

## ADDED Requirements

### Requirement: Autorización del ramo de la póliza

Un Suplemento DEBE (SHALL) repartirse y decidirse con la Autorización del ramo de su póliza, para la mayor de las dos sumas: la contratada y la pedida.

#### Scenario: Póliza de Life

- **GIVEN** un Suplemento de una póliza de Life
- **WHEN** se reparte
- **THEN** va a quien tiene límite en Life, aunque otra persona tenga más en Property

Prueba: `backend/tests/test_authority.py::test_an_endorsement_uses_the_authority_of_its_policy`
