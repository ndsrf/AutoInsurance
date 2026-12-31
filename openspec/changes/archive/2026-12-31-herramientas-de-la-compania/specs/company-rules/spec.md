## ADDED Requirements

### Requirement: Quién aprueba una Herramienta

Una Herramienta nueva o cambiada DEBE (SHALL) aprobarla Gobierno IA. Si un Ramo la usa, también DEBE (SHALL) aprobarla el sénior de ese Ramo. Antes, la evaluación DEBE (SHALL) comprobar que el servicio contesta lo que
dice su fichero.

#### Scenario: Cambia el servidor de Catastro

- **GIVEN** un borrador que lleva Catastro a otra dirección
- **WHEN** lo aprueba solo el sénior de Property
- **THEN** sigue sin regir hasta que lo aprueba Gobierno IA

Prueba: `backend/tests/test_tools.py::test_a_tool_is_approved_by_governance_and_by_its_line`

#### Scenario: El servicio no contesta

- **GIVEN** un borrador con una Herramienta cuyo servicio no responde
- **WHEN** se evalúa
- **THEN** no la supera y no se puede aprobar

Prueba: `backend/tests/test_tools.py::test_a_tool_that_does_not_answer_cannot_be_approved`

#### Scenario: Añadirla desde el portal

- **GIVEN** el fichero que ha preparado un developer
- **WHEN** se sube en Reglas
- **THEN** se añade al borrador, o se dice qué corregir

Prueba: `backend/tests/test_tools.py::test_the_portal_reads_a_loose_file`

## MODIFIED Requirements

### Requirement: Las aprueba quien responde de cada parte

Una versión DEBE (SHALL) aprobarla alguien que no la haya escrito ni editado. Property, Life y Suplementos los aprueba suscripción sénior
con Autorización en ese ramo; siniestros, siniestros sénior; pagos y primas, Finanzas sénior, también con Autorización en esa área. Gobierno IA
puede escribirlas, pero de ellas solo aprueba las Herramientas. Si cambia varias partes, hacen falta todas las aprobaciones. Quien
aprueba consta como Responsable de esas reglas.

#### Scenario: Quien las escribe

- **GIVEN** una versión evaluada
- **WHEN** la aprueba quien la escribió
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_version_needs_its_evaluation_and_another_person`

#### Scenario: Quien no responde de esa parte

- **GIVEN** un cambio de Property
- **WHEN** lo aprueba Gobierno IA, o un sénior sin Autorización en Property
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_only_whoever_answers_for_a_section_approves_it`

#### Scenario: Cambio en varias partes

- **GIVEN** un cambio en Property y en siniestros
- **WHEN** lo aprueba solo una de las dos personas
- **THEN** sigue sin regir hasta que aprueba la otra

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_change_in_several_sections_needs_every_approval`

#### Scenario: Borrador editado

- **GIVEN** un borrador ya evaluado
- **WHEN** otra persona lo edita
- **THEN** pierde la evaluación y las aprobaciones, y quien edita ya no puede aprobarlo

Prueba: `backend/tests/test_rules_lifecycle.py::test_editing_a_draft_voids_what_was_done_and_makes_you_its_author`

