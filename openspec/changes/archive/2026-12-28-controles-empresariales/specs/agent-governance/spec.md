## ADDED Requirements

### Requirement: Dos personas para cambiar un agente

El sistema DEBE (SHALL) exigir que promocione una versión alguien distinto de quien la creó, y que reactive un agente alguien distinto de quien lo pausó.

#### Scenario: Quien crea intenta promocionar

- **GIVEN** un borrador evaluado
- **WHEN** lo promociona quien lo creó
- **THEN** se rechaza

Prueba: `backend/tests/test_model_lifecycle.py`

### Requirement: Modelo propio del borrador

Un borrador DEBE (SHALL) poder cambiar de proveedor y de modelo, y se evalúa con ellos. Con el lector simulado no se puede promocionar un cambio de prompt ni de modelo.

#### Scenario: Borrador con otro modelo

- **GIVEN** un borrador con otro proveedor
- **WHEN** se evalúa
- **THEN** la evaluación usa ese modelo

Prueba: `backend/tests/test_controls.py::test_an_evaluation_uses_the_model_of_the_draft`

### Requirement: La respuesta no supera el presupuesto

El sistema DEBE (SHALL) limitar la respuesta del modelo a lo que quede del presupuesto, también al probar un PDF sin Expediente.

#### Scenario: Queda poco presupuesto

- **GIVEN** un presupuesto de 4000 tokens y una petición de 1500
- **WHEN** se reserva la llamada
- **THEN** la respuesta no puede pasar de 2500

Prueba: `backend/tests/test_controls.py::test_the_answer_cannot_exceed_what_is_left_of_the_budget`

### Requirement: Resumen de Shadow

El sistema DEBE (SHALL) contar en cuántos Expedientes comparados la versión en Shadow habría decidido otra cosa.

#### Scenario: Una discrepancia de dos

- **GIVEN** dos Expedientes comparados y uno distinto
- **WHEN** se consulta el agente
- **THEN** consta 1 de 2

Prueba: `backend/tests/test_controls.py::test_shadow_disagreements_are_counted`

### Requirement: Un modelo que inventa no pasa

El Golden Dataset DEBE (SHALL) bloquear un modelo que afirme cifras que el documento no dice.

#### Scenario: Modelo defectuoso

- **GIVEN** un modelo que cambia los importes
- **WHEN** se evalúa
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_controls.py::test_a_flawed_model_does_not_pass_the_golden_dataset`
