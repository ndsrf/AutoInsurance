## ADDED Requirements

### Requirement: Una decisión automática nombra a quien responde de sus reglas

Lo que se decide sin intervención DEBE (SHALL) figurar como hecho por el Sistema, con cada versión de reglas y de tarifa aplicada y la persona responsable de cada una. NO DEBE (SHALL NOT) figurar a nombre de quien envió el documento ni de nadie que no lo haya decidido.

#### Scenario: Aprobación automática

- **GIVEN** una solicitud de Property que se aprueba sola
- **WHEN** termina
- **THEN** el Expediente guarda la versión del agente y la de la tarifa, cada una con su responsable

Prueba: `backend/tests/test_authority.py::test_an_automatic_decision_names_its_rules_and_who_answers_for_them`

#### Scenario: Quien envía no decide

- **GIVEN** un documento enviado con la sesión de una persona
- **WHEN** el sistema lo evalúa y decide
- **THEN** la auditoría dice Sistema y conserva aparte quién lo envió

Prueba: `backend/tests/test_authority.py::test_the_system_does_not_act_in_the_name_of_the_sender`

#### Scenario: Tras una corrección aprueba una persona

- **GIVEN** un Expediente corregido por una persona
- **WHEN** se aprueba
- **THEN** la póliza se emite en nombre de quien la aprueba

Prueba: `backend/tests/test_authority.py::test_a_corrected_case_is_issued_in_the_name_of_who_approves`

### Requirement: Responsable de cada versión de agente

Cada versión activa de un agente DEBE (SHALL) tener un Responsable de las reglas: la persona que la promocionó.

#### Scenario: Promoción de una versión

- **GIVEN** un borrador que supera la evaluación
- **WHEN** otra persona lo promociona
- **THEN** esa persona consta como su responsable

Prueba: `backend/tests/test_model_lifecycle.py`
