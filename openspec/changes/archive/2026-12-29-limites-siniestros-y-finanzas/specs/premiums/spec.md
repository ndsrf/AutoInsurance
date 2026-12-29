## ADDED Requirements

### Requirement: Límite de quien acepta un cobro

Para aceptar un cobro, la Autorización en primas de quien decide DEBE (SHALL) cubrir la mayor cantidad entre la prima esperada y la recibida.

#### Scenario: Cobro distinto de la prima

- **GIVEN** una prima de 3.200 EUR de la que han llegado 100 EUR, u otra en la que han llegado 4.000 EUR
- **WHEN** la acepta una persona de Finanzas
- **THEN** su límite tiene que cubrir 3.200 EUR en el primer caso y 4.000 EUR en el segundo

Prueba: `backend/tests/test_authority.py::test_a_premium_mismatch_counts_the_larger_amount`
