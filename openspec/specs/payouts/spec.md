# Especificación: Pagos de siniestros

**Personas:** [Finanzas](../../../docs/personas.md#finance), [Finanzas sénior](../../../docs/personas.md#senior_finance)

## Purpose

Ejecutar la transferencia de un siniestro aprobado con controles deterministas, sin pagar dos veces.

## Requirements

### Requirement: Pago automático limitado

Un pago DEBE (SHALL) ejecutarse sin personas solo si no supera 1.000 EUR y ningún control lo impide.

#### Scenario: Importe bajo

- **GIVEN** una orden de 480 EUR
- **WHEN** el workflow se ejecuta
- **THEN** queda en `PAID` con una llamada al banco

Prueba: `backend/tests/test_workflows.py::test_low_value_payout_is_automatic`

### Requirement: 4 ojos en lo que no es automático

Un pago que requiere revisión DEBE (SHALL) recibir 4 ojos de Finanzas.

#### Scenario: Misma persona dos veces

- **GIVEN** una orden de 2.450 EUR en la cola
- **WHEN** la misma persona firma dos veces o firma otro rol
- **THEN** se rechaza y no hay transferencia hasta la segunda persona

Prueba: `backend/tests/test_workflows.py::test_four_eyes_rejects_the_same_approver`

#### Scenario: Tope agotado

- **GIVEN** sin margen en el Tope diario (50.000 EUR)
- **WHEN** llega una orden de 100 EUR
- **THEN** pasa a la cola con ese motivo

Prueba: `backend/tests/test_workflows.py::test_daily_cap_forces_four_eyes`

### Requirement: Controles que bloquean

Un IBAN no válido, un beneficiario sancionado, un titular que no coincide o un siniestro no aprobado DEBE (SHALL) bloquear el pago.

#### Scenario: Reglas de bloqueo

- **GIVEN** las comprobaciones de una orden
- **WHEN** falla alguna de ellas
- **THEN** el pago se bloquea; si el banco no confirma el titular, solo pasa a revisión

Prueba: `backend/tests/test_rules.py::test_payout_blockers`

#### Scenario: IBAN erróneo

- **GIVEN** una orden con dígitos de control incorrectos
- **WHEN** se ejecuta el workflow
- **THEN** queda en `BLOCKED` sin transferencia

Prueba: `backend/tests/test_workflows.py::test_invalid_iban_blocks_the_payment`

### Requirement: Sin pagos duplicados

Los reintentos de una transferencia DEBEN (SHALL) usar la misma Clave de idempotencia.

#### Scenario: Respuesta perdida

- **GIVEN** el banco paga pero la respuesta se pierde dos veces
- **WHEN** la activity reintenta
- **THEN** hay tres llamadas y una sola transferencia

Prueba: `backend/tests/test_workflows.py::test_lost_bank_response_does_not_pay_twice`

### Requirement: Kill Switch en el último instante

La activity de transferencia DEBE (SHALL) comprobar el Kill Switch de pagos antes de ordenar un pago automático.

#### Scenario: Pausa justo antes del banco

- **GIVEN** el Kill Switch se activa tras las comprobaciones
- **WHEN** se intenta transferir
- **THEN** no sale dinero, se libera la reserva del tope y la orden pasa a la cola

Prueba: `backend/tests/test_workflows.py::test_kill_switch_at_the_last_moment_stops_the_transfer`

### Requirement: Reintento tras un Kill Switch

Si el Kill Switch se activa entre reintentos, el sistema DEBE (SHALL) comprobar en el banco si la transferencia ya salió antes de darla por no pagada.

#### Scenario: El banco ya pagó

- **GIVEN** una transferencia enviada cuya respuesta se perdió
- **WHEN** se activa el Kill Switch y se reintenta
- **THEN** consta como pagada y no se repite

Prueba: `backend/tests/test_model_payments.py::test_kill_switch_between_retries_does_not_lose_track_of_money_already_sent`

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

### Requirement: Límites de pago de la Compañía

El pago DEBE (SHALL) usar el límite automático, el Tope diario y los criterios de la Versión de reglas fijada al ordenarlo, y NO DEBE (SHALL NOT)
cambiar de versión después.

#### Scenario: Otras reglas de pago

- **GIVEN** unas reglas con otro límite automático
- **WHEN** se ordena un pago
- **THEN** se ejecuta solo o espera sus 4 ojos según esas reglas, y nadie puede cambiárselas

Prueba: `backend/tests/test_company_rules.py::test_a_payout_follows_the_rules_and_never_changes_them`
