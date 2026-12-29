## ADDED Requirements

### Requirement: Límite de cada firmante

Cada firma de un pago DEBE (SHALL) ser de una persona de Finanzas cuya Autorización en pagos cubra el importe entero. El límite DEBE (SHALL) leerse al firmar.

#### Scenario: La segunda firma no llega

- **GIVEN** un pago de 2.300 EUR firmado por quien tiene ese límite
- **WHEN** firma otra persona con límite de 2.299,99 EUR
- **THEN** se rechaza y no sale dinero hasta que firme alguien cuyo límite lo cubra

Prueba: `backend/tests/test_authority.py::test_each_signature_covers_the_whole_payment`

#### Scenario: Los límites cambian entre firmas

- **GIVEN** cualquier secuencia de pagos, firmas, cambios de límite y Kill Switch
- **WHEN** se ejecutan los pagos
- **THEN** solo sale el dinero de los automáticos y de los que tienen dos firmas con límite suficiente al firmar

Prueba: `backend/tests/test_model_payments.py`

#### Scenario: La API responde antes

- **GIVEN** personas sin límite suficiente en siniestros, pagos o primas
- **WHEN** intentan decidir
- **THEN** la API responde 403 sin llegar al workflow

Prueba: `backend/tests/test_authority.py::test_the_api_applies_the_limit_of_every_area`
