## ADDED Requirements

### Requirement: Límites de pago de la Compañía

El pago DEBE (SHALL) usar el límite automático, el Tope diario y los criterios de la Versión de reglas fijada al ordenarlo, y NO DEBE (SHALL NOT)
cambiar de versión después.

#### Scenario: Otras reglas de pago

- **GIVEN** unas reglas con otro límite automático
- **WHEN** se ordena un pago
- **THEN** se ejecuta solo o espera sus 4 ojos según esas reglas, y nadie puede cambiárselas

Prueba: `backend/tests/test_company_rules.py::test_a_payout_follows_the_rules_and_never_changes_them`
