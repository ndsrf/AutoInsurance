## ADDED Requirements

### Requirement: Dos personas para promocionar una tarifa

El sistema DEBE (SHALL) exigir que promocione una Versión de producto alguien distinto de quien la creó.

#### Scenario: Quien crea intenta promocionar

- **GIVEN** una versión evaluada
- **WHEN** la promociona quien la creó
- **THEN** se rechaza

Prueba: `backend/tests/test_model_lifecycle.py`
