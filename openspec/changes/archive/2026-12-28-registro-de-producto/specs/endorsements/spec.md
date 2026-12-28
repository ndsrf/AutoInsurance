## ADDED Requirements

### Requirement: Tarifa de la póliza

La variación de prima DEBE (SHALL) calcularse con la versión de producto que guarda la póliza. Una póliza anterior al
Registro de producto usa `v1`.

#### Scenario: Suplemento tras cambiar la tarifa

- **GIVEN** una póliza calculada con `v1` y `v2` ya activa
- **WHEN** llega un Suplemento
- **THEN** la variación se calcula con `v1`

Prueba: `backend/tests/test_product.py::test_an_endorsement_uses_the_tariff_of_its_policy`

### Requirement: Sin edad supuesta

Un Suplemento sobre una póliza de Life sin edad o sin el dato de fumador DEBE (SHALL) pasar a la Cola humana sin
variación de prima, y no se puede aprobar hasta que una persona introduce el dato.

#### Scenario: Póliza sin edad

- **GIVEN** una póliza de Life que no guarda la edad
- **WHEN** llega un aumento de capital
- **THEN** no se calcula con una edad supuesta; una persona la introduce, se calcula y se puede aprobar

Prueba: `backend/tests/test_product.py::test_an_endorsement_asks_for_the_missing_age`
