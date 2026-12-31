## ADDED Requirements

### Requirement: Duración de la póliza

La póliza DEBE (SHALL) durar lo que pida la solicitud y, si no dice nada, un año. Fuera de los meses que admite el Ramo la ve una persona, y una que no es de vida NO DEBE (SHALL NOT) pasar de diez años.

#### Scenario: Meses admitidos

- **GIVEN** un Ramo que admite de 3 a 12 meses
- **WHEN** se piden 2, 3 o 13
- **THEN** solo la de 3 sigue sin una persona

Prueba: `backend/tests/test_contract.py::test_the_company_says_how_long_a_policy_may_last`

#### Scenario: Fechas imposibles

- **GIVEN** un vencimiento sin fecha de efecto, anterior a ella o a más de diez años
- **WHEN** alguien intenta aprobarla
- **THEN** no puede hasta corregirlo

Prueba: `backend/tests/test_contract.py::test_what_nobody_can_approve`

#### Scenario: Póliza temporal

- **GIVEN** una solicitud de dos meses
- **WHEN** una persona la aprueba
- **THEN** la Oferta cobra dos doceavas partes de la prima anual

Prueba: `backend/tests/test_contract.py::test_a_short_policy_is_seen_by_a_person_and_costs_its_part`

#### Scenario: Sí tardío

- **GIVEN** una fecha de efecto que ya ha pasado
- **WHEN** el bróker acepta
- **THEN** la póliza empieza ese día, dura lo mismo y cuesta lo mismo

Prueba: `backend/tests/test_contract.py::test_accepting_late_moves_the_dates_and_not_the_price`

### Requirement: Prima neta, recargo e impuestos por separado

La Oferta DEBE (SHALL) decir la prima neta, el recargo por fraccionar, cada impuesto, el total y sus recibos. Los recibos DEBEN (SHALL) sumar el total, y la póliza se emite con los de la Oferta aceptada.

#### Scenario: Cualquier importe

- **GIVEN** cualquier prima, duración y forma de pago
- **WHEN** se calculan los recibos
- **THEN** suman el total al céntimo

Prueba: `backend/tests/test_contract.py::test_receipts_always_add_up_to_the_total`

#### Scenario: Pago trimestral

- **GIVEN** una solicitud con pago trimestral y una cuenta
- **WHEN** el bróker acepta la Oferta
- **THEN** el PAS recibe los mismos cuatro recibos, y el correo no enseña la cuenta entera

Prueba: `backend/tests/test_contract.py::test_the_policy_carries_what_the_broker_accepted`

#### Scenario: Forma de pago no ofrecida

- **GIVEN** una Compañía sin pago mensual
- **WHEN** la solicitud lo pide
- **THEN** no se puede aprobar hasta elegir otra

Prueba: `backend/tests/test_contract.py::test_a_payment_the_company_does_not_offer`

#### Scenario: Cuenta errónea

- **GIVEN** un IBAN que no es válido
- **WHEN** se intenta aprobar
- **THEN** hay que corregirlo antes

Prueba: `backend/tests/test_contract.py::test_a_wrong_account_is_corrected_before_offering`

### Requirement: Persona asegurada y beneficiarios

Un seguro de personas DEBE (SHALL) decir a quién se asegura. Si no es el tomador, DEBE (SHALL) constar su NIF y una persona comprueba su consentimiento.

#### Scenario: Otra persona asegurada

- **GIVEN** una empresa que asegura a una empleada
- **WHEN** llega la solicitud
- **THEN** la ve una persona y, al emitir, la póliza lleva su nombre, su NIF y los beneficiarios

Prueba: `backend/tests/test_contract.py::test_another_insured_person_reaches_the_policy`

#### Scenario: Mismo NIF

- **GIVEN** un asegurado con el NIF del tomador y el nombre escrito de otra manera
- **WHEN** se revisa
- **THEN** es la misma persona

Prueba: `backend/tests/test_contract.py::test_the_same_nif_is_the_same_person_however_it_is_written`

#### Scenario: Expediente anterior

- **GIVEN** un Expediente que se leyó sin estos datos
- **WHEN** se revisa
- **THEN** no se le piden

Prueba: `backend/tests/test_contract.py::test_a_case_from_before_is_never_asked_for_the_contract`
