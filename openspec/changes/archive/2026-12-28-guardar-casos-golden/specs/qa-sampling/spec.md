## ADDED Requirements

### Requirement: Guardar un caso raro

Suscripción sénior DEBE (SHALL) poder guardar un Expediente de Property o Life con PDF como caso del Golden Dataset, esté o no
en la muestra. La persona DEBE (SHALL) indicar la decisión esperada y confirmar los datos correctos.

#### Scenario: Se guarda lo que se ha revisado

- **GIVEN** la vista previa del texto anonimizado
- **WHEN** la persona guarda ese mismo texto
- **THEN** el caso queda en el Golden Dataset; si el texto ya no es el que vio, se responde 409

Prueba: `backend/tests/test_golden.py::test_only_what_the_person_reviewed_is_saved`

#### Scenario: Un dato que el documento no lleva

- **GIVEN** un valor esperado que no aparece en el texto anonimizado
- **WHEN** se pide la vista previa
- **THEN** se rechaza y se nombra el dato, porque ningún agente podría acertarlo

Prueba: `backend/tests/test_golden.py::test_a_wrong_expected_value_is_not_accepted`

### Requirement: Solo suscripción sénior guarda y retira casos

Guardar y retirar un caso DEBE (SHALL) exigir el rol de suscripción sénior. Retirarlo borra el caso y anota el motivo en la
auditoría.

#### Scenario: Otros roles

- **GIVEN** una suscriptora y una persona de Gobierno IA
- **WHEN** intentan guardar o retirar un caso
- **THEN** se responde 403

Prueba: `backend/tests/test_golden.py::test_only_senior_underwriting_saves_and_withdraws`
