## ADDED Requirements

### Requirement: Duración, formas de pago e impuestos de la Compañía

Cada Ramo DEBE (SHALL) decir cuántos meses puede durar una póliza sin una persona, qué formas de pago ofrece con su recargo y qué impuestos se cobran con la prima. Unas reglas sin estas condiciones siguen valiendo: un año, pago anual y sin impuestos.

#### Scenario: Condiciones sin sentido

- **GIVEN** un mínimo de meses mayor que el máximo, un recargo en el pago anual o un impuesto del 800 %
- **WHEN** se comprueba el Paquete de reglas
- **THEN** se rechaza y se dice por qué

Prueba: `backend/tests/test_contract.py::test_conditions_that_make_no_sense_are_rejected`

#### Scenario: Reglas guardadas antes

- **GIVEN** un Paquete de reglas sin estas condiciones
- **WHEN** se lee y se vuelve a guardar
- **THEN** conserva su huella

Prueba: `backend/tests/test_contract.py::test_a_package_without_the_new_conditions_keeps_its_digest`
