## MODIFIED Requirements

### Requirement: Tarifa de la póliza

La variación de prima DEBE (SHALL) calcularse con la Versión de reglas que guarda la póliza, y los límites automáticos son los que rigen
al pedirlo. Una póliza anterior a los Paquetes de reglas conserva la Versión de producto con la que se calculó.

#### Scenario: Suplemento tras cambiar la tarifa

- **GIVEN** una póliza calculada con `v1` y `v2` ya en vigor
- **WHEN** llega un Suplemento
- **THEN** la variación se calcula con `v1` y decide el límite de `v2`

Prueba: `backend/tests/test_company_rules.py::test_an_endorsement_uses_the_prices_of_its_policy_and_the_limits_in_force`

#### Scenario: Póliza anterior a los paquetes

- **GIVEN** una póliza con su Versión de producto y sin Versión de reglas
- **WHEN** llega un Suplemento
- **THEN** la variación se calcula con aquella tarifa

Prueba: `backend/tests/test_product.py::test_an_endorsement_uses_the_tariff_of_its_policy`
