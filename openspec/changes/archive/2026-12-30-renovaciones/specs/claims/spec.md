## ADDED Requirements

### Requirement: La póliza del día en que ocurrió

Un siniestro DEBE (SHALL) comprobarse con las condiciones que tenía la póliza el día en que ocurrió, aunque después se haya renovado.

#### Scenario: Siniestro anterior a la Renovación

- **GIVEN** una póliza renovada con otra Franquicia
- **WHEN** llega un parte de antes de la Renovación
- **THEN** se aplica la Franquicia de entonces

Prueba: `backend/tests/test_renewals.py::test_the_new_period_starts_by_itself`  
Prueba: `backend/tests/test_renewal_flow.py::test_a_claim_is_checked_with_the_policy_of_that_day`
