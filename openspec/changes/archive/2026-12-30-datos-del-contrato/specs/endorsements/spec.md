## ADDED Requirements

### Requirement: Impuestos de un Suplemento

El recibo de un Suplemento DEBE (SHALL) llevar los impuestos de su póliza. Si ya hay una Renovación preparada, sus recibos se calculan de nuevo.

#### Scenario: Más suma asegurada

- **GIVEN** una póliza con impuestos sobre la prima y sobre la suma asegurada
- **WHEN** un Suplemento sube las dos
- **THEN** se cobra la diferencia con los dos impuestos

Prueba: `backend/tests/test_contract.py::test_an_endorsement_pays_the_taxes_of_its_policy`

#### Scenario: Renovación preparada

- **GIVEN** una Renovación aceptada que aún no ha empezado
- **WHEN** se firma un Suplemento
- **THEN** sus recibos suman la prima nueva

Prueba: `backend/tests/test_contract.py::test_an_endorsement_recalculates_the_receipts_of_the_coming_period`
