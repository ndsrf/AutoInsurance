# Especificación: Siniestros

**Personas:** [Bróker](../../../docs/personas.md#broker), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Siniestros sénior](../../../docs/personas.md#senior_claims)

## Purpose

Comprobar la póliza, consultar el fraude, calcular lo que corresponde pagar y decidir entre aprobar, rechazar, revisar o derivar a SIU.

## Requirements

### Requirement: Póliza firmada y vigente

Un siniestro sobre una póliza inexistente, sin firmar o fuera de vigencia DEBE (SHALL) rechazarse, salvo que la lectura de póliza o fecha sea dudosa.

#### Scenario: Controles contra el PAS

- **GIVEN** una póliza inexistente, sin firmar o una fecha anterior al inicio
- **WHEN** se verifica
- **THEN** se rechaza; el primer y el último día de vigencia se admiten

Prueba: `backend/tests/test_rules.py::test_claim_requires_signed_policy_in_force`

#### Scenario: Póliza sin firmar

- **GIVEN** un parte sobre una Póliza sin firmar
- **WHEN** el workflow termina
- **THEN** queda en `REJECTED` sin consultar el fraude ni crear pago

Prueba: `backend/tests/test_workflows.py::test_claim_on_unsigned_policy_stops_before_fraud_and_payment`

### Requirement: Fraude alto a SIU

Un Semáforo de fraude rojo DEBE (SHALL) derivar el siniestro a SIU sin orden de pago.

#### Scenario: Semáforo rojo

- **GIVEN** el motor de fraude devuelve rojo
- **WHEN** se procesa el siniestro
- **THEN** queda en `SIU` y no se lanza ningún pago

Prueba: `backend/tests/test_workflows.py::test_high_fraud_goes_to_siu_without_payment`

#### Scenario: Factura duplicada

- **GIVEN** una factura que el motor ya conoce
- **WHEN** se presenta
- **THEN** el semáforo es rojo y se deriva a SIU

Prueba: `scripts/run_demo.py`

### Requirement: Revisión por importe, cobertura o fraude

El siniestro DEBE (SHALL) pasar a la Cola humana si lo pagable supera 3.000 EUR o no llega a superar la Franquicia, si la cobertura no está contratada o si el fraude es ámbar.

#### Scenario: Umbrales

- **GIVEN** una póliza con Franquicia de 150 EUR
- **WHEN** se reclaman 3.150, 3.151 o 100 EUR, un robo no cubierto o hay alerta ámbar
- **THEN** solo 3.150 EUR se aprueba automáticamente

Prueba: `backend/tests/test_rules.py::test_claim_decision_and_deductible`

### Requirement: Pago neto de franquicia

Un siniestro aprobado DEBE (SHALL) lanzar el pago por el importe reclamado, limitado a la suma asegurada, menos la Franquicia.

#### Scenario: Reclamación de 800 EUR

- **GIVEN** una póliza con Franquicia de 150 EUR
- **WHEN** se aprueba el siniestro
- **THEN** queda en `PAYMENT_PENDING` y se ordena un pago de 650 EUR

Prueba: `backend/tests/test_workflows.py::test_clear_claim_triggers_payout_net_of_deductible`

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

### Requirement: Criterios de siniestros de la Compañía

El siniestro DEBE (SHALL) decidirse con el límite y los criterios de la Versión de reglas fijada al abrirlo.

#### Scenario: Otro límite

- **GIVEN** unas reglas con un límite automático de 100 EUR
- **WHEN** llega un siniestro que antes se aprobaba solo
- **THEN** espera a una persona, y siniestros sénior puede pasarlo a las reglas en vigor

Prueba: `backend/tests/test_company_rules.py::test_a_claim_follows_the_rules_of_the_company`

### Requirement: La causa de un siniestro se entiende

La cobertura, las exclusiones y los documentos que dependen de la causa de un siniestro DEBEN (SHALL) buscarse también por su significado. Si no está escrita como en las reglas y eso cambia algo, lo DEBE (SHALL) decidir una persona.

#### Scenario: Una gotera

- **GIVEN** una póliza con la cobertura Agua
- **WHEN** llega un parte por «Gotera del vecino»
- **THEN** se propone el pago por Agua y lo decide una persona

Prueba: `backend/tests/test_fitting.py::test_a_claim_told_in_other_words_finds_its_cover`

### Requirement: La póliza del día en que ocurrió

Un siniestro DEBE (SHALL) comprobarse con las condiciones que tenía la póliza el día en que ocurrió, aunque después se haya renovado.

#### Scenario: Siniestro anterior a la Renovación

- **GIVEN** una póliza renovada con otra Franquicia
- **WHEN** llega un parte de antes de la Renovación
- **THEN** se aplica la Franquicia de entonces

Prueba: `backend/tests/test_renewals.py::test_the_new_period_starts_by_itself`  
Prueba: `backend/tests/test_renewal_flow.py::test_a_claim_is_checked_with_the_policy_of_that_day`
