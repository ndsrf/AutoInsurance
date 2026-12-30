# Especificación: Conciliación de primas

**Personas:** [Finanzas](../../../docs/personas.md#finance), [Finanzas sénior](../../../docs/personas.md#senior_finance)

## Purpose

Casar un justificante de transferencia con la prima pendiente en el PAS y esperar a que el banco confirme los fondos.

## Requirements

### Requirement: Espera de fondos

El sistema DEBE (SHALL) esperar la confirmación del banco antes de registrar el cobro en el PAS.

#### Scenario: Fondos en tránsito

- **GIVEN** una transferencia en tránsito
- **WHEN** el banco la confirma más tarde
- **THEN** pasa por `IN_TRANSIT` y acaba en `PREMIUM_PAID` con un solo registro en el PAS

Prueba: `backend/tests/test_workflows.py::test_premium_waits_for_funds_and_updates_pas`

### Requirement: Aviso del banco

La señal `bank_movement` DEBE (SHALL) adelantar la consulta al banco sin esperar al temporizador.

#### Scenario: Temporizador de una hora

- **GIVEN** un Expediente en `IN_TRANSIT`
- **WHEN** llega la señal y los fondos están confirmados
- **THEN** acaba en `PREMIUM_PAID`

Prueba: `backend/tests/test_workflows.py::test_bank_signal_wakes_the_workflow_before_the_timer`

### Requirement: Tolerancia

Una diferencia superior a 1 EUR entre lo recibido y lo esperado DEBE (SHALL) ir a la Cola humana de Finanzas sin actualizar el PAS.

#### Scenario: Cálculo

- **GIVEN** una prima de 3.200 EUR
- **WHEN** se reciben 3.199 o 3.050 EUR
- **THEN** el primero cuadra y el segundo no

Prueba: `backend/tests/test_rules.py::test_reconciliation_tolerance`

#### Scenario: Descuadre de 150 EUR

- **GIVEN** el banco confirma 3.050 EUR
- **WHEN** el workflow concilia
- **THEN** pasa a la cola con -150,00 y Finanzas puede rechazarlo

Prueba: `backend/tests/test_workflows.py::test_premium_mismatch_goes_to_finance_and_blocks_pas`

### Requirement: Plazo máximo

Si los fondos no se confirman en el plazo (3 días) el Expediente DEBE (SHALL) pasar a la Cola humana y no poder aprobarse sin ellos.

#### Scenario: Plazo de prueba vencido

- **GIVEN** una transferencia que sigue en tránsito
- **WHEN** se agota el plazo
- **THEN** va a la cola y la aprobación se rechaza

Prueba: `backend/tests/test_workflows.py::test_unpaid_premium_escalates_after_the_deadline`

### Requirement: Aviso del banco durante una firma

Un aviso del banco DEBE (SHALL) no anular una decisión que ya se está firmando.

#### Scenario: El banco avisa mientras se firma

- **GIVEN** una conciliación en revisión
- **WHEN** llega el aviso durante la firma
- **THEN** el Expediente se cierra con la decisión firmada

Prueba: `backend/tests/test_model_review.py::test_bank_notice_while_signing_does_not_break_the_workflow`

### Requirement: Límite de quien acepta un cobro

Para aceptar un cobro, la Autorización en primas de quien decide DEBE (SHALL) cubrir la mayor cantidad entre la prima esperada y la recibida.

#### Scenario: Cobro distinto de la prima

- **GIVEN** una prima de 3.200 EUR de la que han llegado 100 EUR, u otra en la que han llegado 4.000 EUR
- **WHEN** la acepta una persona de Finanzas
- **THEN** su límite tiene que cubrir 3.200 EUR en el primer caso y 4.000 EUR en el segundo

Prueba: `backend/tests/test_authority.py::test_a_premium_mismatch_counts_the_larger_amount`

### Requirement: Tolerancia de la Compañía

La diferencia admitida en un cobro DEBE (SHALL) ser la de la Versión de reglas fijada al empezar la Conciliación de primas.

#### Scenario: Otra tolerancia

- **GIVEN** unas reglas con otra tolerancia
- **WHEN** llega un cobro que no cuadra por menos que ella
- **THEN** se concilia sin una persona

Prueba: `backend/tests/test_company_rules.py::test_a_premium_follows_the_tolerance_of_the_company`

### Requirement: Cobro por recibos

Cada recibo de una póliza fraccionada DEBE (SHALL) cobrarse una sola vez y con su propia referencia. La póliza está cobrada cuando lo están todos.

#### Scenario: Aviso repetido

- **GIVEN** una póliza con cuatro recibos y el primero cobrado
- **WHEN** llega otra vez el mismo cobro
- **THEN** se rechaza y no paga el recibo siguiente

Prueba: `backend/tests/test_contract.py::test_each_receipt_is_collected_once`

#### Scenario: Al corriente de pago

- **GIVEN** dos pólizas con el primer recibo cobrado, y en una el segundo ya vencido
- **WHEN** se consultan
- **THEN** solo la otra está al corriente

Prueba: `backend/tests/test_contract.py::test_up_to_date_is_not_having_overdue_receipts`

### Requirement: Los impuestos no son prima

Al conciliar un cobro, la prima y los impuestos DEBEN (SHALL) ir en asientos distintos.

#### Scenario: Asientos

- **GIVEN** un cobro de 3.200 EUR, de los que 200 son impuestos
- **WHEN** se concilia
- **THEN** se apuntan 3.000 EUR en primas y 200 EUR en impuestos

Prueba: `backend/tests/test_contract.py::test_taxes_are_not_booked_as_premium`
