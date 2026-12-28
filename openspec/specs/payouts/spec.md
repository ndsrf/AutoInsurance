# Especificación: Pagos de siniestros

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
