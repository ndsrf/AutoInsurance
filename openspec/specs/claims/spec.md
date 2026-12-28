# Especificación: Siniestros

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
