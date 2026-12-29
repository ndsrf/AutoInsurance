## MODIFIED Requirements

### Requirement: Solo suscripción sénior guarda y retira casos

Guardar y retirar un caso DEBE (SHALL) exigir el rol de suscripción sénior y Autorización en el ramo. Retirarlo borra el caso y anota el motivo en la
auditoría.

#### Scenario: Otros roles

- **GIVEN** una suscriptora y una persona de Gobierno IA
- **WHEN** intentan guardar o retirar un caso
- **THEN** se responde 403

Prueba: `backend/tests/test_golden.py::test_only_senior_underwriting_saves_and_withdraws`

#### Scenario: Sénior sin autorización en el ramo

- **GIVEN** un sénior con límite 0 en Life
- **WHEN** intenta guardar un Expediente de Life
- **THEN** se responde 403

Prueba: `backend/tests/test_golden.py::test_a_senior_without_authority_in_the_product_saves_nothing`
