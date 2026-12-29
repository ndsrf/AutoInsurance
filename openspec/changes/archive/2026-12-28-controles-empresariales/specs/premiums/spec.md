## ADDED Requirements

### Requirement: Aviso del banco durante una firma

Un aviso del banco DEBE (SHALL) no anular una decisión que ya se está firmando.

#### Scenario: El banco avisa mientras se firma

- **GIVEN** una conciliación en revisión
- **WHEN** llega el aviso durante la firma
- **THEN** el Expediente se cierra con la decisión firmada

Prueba: `backend/tests/test_model_review.py::test_bank_notice_while_signing_does_not_break_the_workflow`
