## ADDED Requirements

### Requirement: Tolerancia de la Compañía

La diferencia admitida en un cobro DEBE (SHALL) ser la de la Versión de reglas fijada al empezar la Conciliación de primas.

#### Scenario: Otra tolerancia

- **GIVEN** unas reglas con otra tolerancia
- **WHEN** llega un cobro que no cuadra por menos que ella
- **THEN** se concilia sin una persona

Prueba: `backend/tests/test_company_rules.py::test_a_premium_follows_the_tolerance_of_the_company`
