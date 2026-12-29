## ADDED Requirements

### Requirement: Factura adjunta al parte

Una factura que llega con el parte DEBE (SHALL) cotejarse con él. Solo si coinciden el número y el importe, y se han podido leer con fiabilidad, el
siniestro puede seguir sin una persona.

#### Scenario: Coincide

- **GIVEN** un parte y una factura con el mismo número e importe
- **WHEN** se procesan
- **THEN** la factura no frena el pago

Prueba: `backend/tests/test_envelopes.py::test_a_matching_invoice_does_not_stop_a_payment`

#### Scenario: Otro importe

- **GIVEN** una factura con un importe distinto al del parte
- **WHEN** se procesan
- **THEN** espera a una persona, que ve los dos

Prueba: `backend/tests/test_envelopes.py::test_an_invoice_for_another_amount_does`

#### Scenario: No se puede comprobar

- **GIVEN** una factura sin importe o que no se ha podido leer
- **WHEN** se procesan
- **THEN** espera a una persona

Prueba: `backend/tests/test_envelopes.py::test_an_invoice_that_cannot_be_checked_waits`
