## ADDED Requirements

### Requirement: El periodo nuevo conserva el contrato

Una Renovación DEBE (SHALL) durar un año y conservar la forma de pago, las personas y la cuenta de la póliza, con los recibos calculados de nuevo.

#### Scenario: Pago semestral

- **GIVEN** una póliza con pago semestral, otra persona asegurada y una cuenta
- **WHEN** el bróker acepta su Renovación
- **THEN** el periodo nuevo sigue igual, y la cuenta entera no sale del PAS

Prueba: `backend/tests/test_contract.py::test_a_renewal_keeps_the_payment_the_people_and_the_account`  
Prueba: `backend/tests/test_contract.py::test_the_new_period_brings_its_receipts_and_keeps_the_account`

### Requirement: Duraciones distintas de un año

Una póliza de menos de un año NO DEBE (SHALL NOT) renovarse. En una de varios, la Siniestralidad DEBE (SHALL) contar la prima de todos sus años.

#### Scenario: Póliza temporal

- **GIVEN** una póliza de seis meses que vence pronto y otra del 1 de enero al 31 de diciembre
- **WHEN** se buscan vencimientos
- **THEN** solo se abre la segunda

Prueba: `backend/tests/test_contract.py::test_a_temporary_policy_simply_ends`

#### Scenario: Tres años

- **GIVEN** una póliza de Life de tres años
- **WHEN** se renueva
- **THEN** los siniestros se comparan con tres primas y la edad sube tres años

Prueba: `backend/tests/test_contract.py::test_several_years_count_in_the_claims_ratio_and_in_the_age`
