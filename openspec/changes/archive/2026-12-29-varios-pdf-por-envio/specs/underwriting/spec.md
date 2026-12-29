## ADDED Requirements

### Requirement: Documentos que ve una persona

Un Expediente con un documento médico, un informe o un documento sin reconocer DEBE (SHALL) esperar a una persona, aunque ese documento no
aporte ningún dato.

#### Scenario: Informe sin ningún dato

- **GIVEN** una solicitud que las reglas aprobarían y un documento médico, un informe u otro sin reconocer
- **WHEN** se procesa
- **THEN** queda en la Cola humana y el motivo nombra el documento

Prueba: `backend/tests/test_envelopes.py::test_what_no_field_collects_is_seen_by_a_person`
