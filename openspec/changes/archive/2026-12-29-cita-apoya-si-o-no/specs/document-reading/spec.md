## ADDED Requirements

### Requirement: La cita apoya un sí o un no

Un dato de sí o no leído con IA DEBE (SHALL) quedar sin verificar si la frase de su cita no contesta lo mismo, no contesta o dice las dos cosas.

#### Scenario: Cita contraria, dudosa o recortada

- **GIVEN** un documento que dice «No fuma», «Fumador: No consta» o «Fumador: Sí / No»
- **WHEN** el modelo contesta «Sí» con esa cita, entera o recortada
- **THEN** el dato queda sin verificar y con confianza 0

Prueba: `backend/tests/test_agent.py::test_the_quote_must_support_a_yes_or_a_no`

#### Scenario: El modelo que inventa

- **GIVEN** una carta que dice «No fuma» y el modelo simulado `inventor`
- **WHEN** se lee
- **THEN** «Fumador: Sí» no se da por verificado

Prueba: `backend/tests/test_models.py::test_the_inventor_cannot_turn_a_no_into_a_yes`
