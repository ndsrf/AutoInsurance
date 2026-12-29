# Delta: Suplementos

## ADDED Requirements

### Requirement: Solo se consulta lo que puede cambiar

Un Suplemento DEBE (SHALL) repetir solo las Consultas cuya respuesta puede cambiar con lo que pide.

#### Scenario: Una póliza emitida con el formato anterior

- **GIVEN** una póliza de Property emitida con las reglas de entonces, y otra con las de ahora
- **WHEN** las dos piden el mismo aumento de suma
- **THEN** la variación de prima es la misma y no se consulta la siniestralidad

Prueba: `backend/tests/test_old_rules.py::test_a_policy_with_old_rules_can_still_be_changed`

#### Scenario: Cambio de dirección

- **GIVEN** una póliza de Property
- **WHEN** pide otra dirección
- **THEN** se comparan las dos, y una que no se reconoce la ve una persona

Prueba: `backend/tests/test_old_rules.py::test_moving_a_property_policy_compares_both_addresses`
