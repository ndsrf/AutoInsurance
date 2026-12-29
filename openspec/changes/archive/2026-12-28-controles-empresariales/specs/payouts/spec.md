## ADDED Requirements

### Requirement: Reintento tras un Kill Switch

Si el Kill Switch se activa entre reintentos, el sistema DEBE (SHALL) comprobar en el banco si la transferencia ya salió antes de darla por no pagada.

#### Scenario: El banco ya pagó

- **GIVEN** una transferencia enviada cuya respuesta se perdió
- **WHEN** se activa el Kill Switch y se reintenta
- **THEN** consta como pagada y no se repite

Prueba: `backend/tests/test_model_payments.py::test_kill_switch_between_retries_does_not_lose_track_of_money_already_sent`
