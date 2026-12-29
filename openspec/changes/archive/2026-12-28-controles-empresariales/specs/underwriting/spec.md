## ADDED Requirements

### Requirement: Cambiar los datos anula la prima ajustada

Al corregir datos o recibir respuesta del bróker, el sistema DEBE (SHALL) descartar las firmas y la prima ajustada.

#### Scenario: Corrección después de ajustar

- **GIVEN** una prima ajustada con una firma
- **WHEN** se corrige un dato
- **THEN** la prima ajustada no se aplica

Prueba: `backend/tests/test_model_review.py::test_correction_discards_the_signed_premium_adjustment`
