## ADDED Requirements

### Requirement: Un cambio cuenta si lo dice el correo

Un cambio que devuelve el agente de Ofertas DEBE (SHALL) contar solo si su frase está en el correo y dice ese día o esa cobertura. Si no, DEBE (SHALL) quedar como algo pendiente que ve una persona.

#### Scenario: Un valor que la frase no dice

- **GIVEN** un modelo que devuelve otro día, o una cobertura con otro nombre
- **WHEN** se comprueba
- **THEN** no cuenta como cambio y lo ve una persona

Prueba: `backend/tests/test_offer_changes.py::test_a_change_that_the_words_do_not_back_is_left_to_a_person`

