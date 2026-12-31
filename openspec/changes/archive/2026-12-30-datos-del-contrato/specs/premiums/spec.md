## ADDED Requirements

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
