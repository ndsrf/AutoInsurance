## ADDED Requirements

### Requirement: Límite de quien aprueba un siniestro

Para aprobar un siniestro, la Autorización en siniestros de quien decide DEBE (SHALL) cubrir el importe a pagar, ya descontada la Franquicia. Con límite 0, o sin límite, NO DEBE (SHALL NOT) decidir, corregir ni pedir datos.

#### Scenario: Importe por encima de su límite

- **GIVEN** un siniestro con 9.000 EUR a pagar y una tramitadora con límite de 5.000 EUR
- **WHEN** intenta aprobarlo
- **THEN** se rechaza y no se ordena ningún pago; lo aprueba otra persona con límite de 9.000 EUR

Prueba: `backend/tests/test_authority.py::test_a_claim_needs_a_limit_for_what_is_paid`

#### Scenario: Rechazar no necesita cubrir el importe

- **GIVEN** una tramitadora con un límite menor que el importe
- **WHEN** rechaza el siniestro con una justificación
- **THEN** queda rechazado

Prueba: `backend/tests/test_authority.py::test_below_the_limit_a_claim_can_still_be_rejected`

#### Scenario: Límite 0 en siniestros

- **GIVEN** una persona con límite 0 en siniestros, aunque lo tenga en otra área
- **WHEN** intenta rechazar o corregir un siniestro
- **THEN** el workflow lo rechaza

Prueba: `backend/tests/test_authority.py::test_with_a_limit_of_zero_nothing_can_be_done`
