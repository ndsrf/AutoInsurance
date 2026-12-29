## ADDED Requirements

### Requirement: Lista cerrada de Consultas

El workflow solo DEBE (SHALL) hacer las Consultas de la `tool_allowlist` de la versión del agente fijada para el Expediente. Los datos del cliente DEBEN
(SHALL) ponerlos el código, y un código CNAE solo se admite si ha salido en una Consulta anterior. Lo rechazado DEBE (SHALL) constar.

#### Scenario: Consulta fuera de la lista

- **GIVEN** un agente que solo tiene permitido el registro mercantil
- **WHEN** pide una ficha CNAE y una transferencia
- **THEN** ninguna de las dos se hace y consta por qué

Prueba: `backend/tests/test_research.py::test_a_lookup_outside_the_list_is_never_made`

#### Scenario: Argumento inventado

- **GIVEN** un agente que escribe un NIF o un código que no ha visto
- **WHEN** propone la Consulta
- **THEN** se rechaza

Prueba: `backend/tests/test_research.py::test_arguments_come_from_the_case_or_from_a_previous_result`

#### Scenario: Lo que ve el modelo

- **GIVEN** una actividad que menciona el nombre y el NIF del cliente
- **WHEN** se pregunta al modelo
- **THEN** recibe marcadores en su lugar y solo la descripción de sus Consultas permitidas

Prueba: `backend/tests/test_research.py::test_the_model_sees_only_its_lookups_and_no_personal_data`

### Requirement: Máximos de la Investigación

La Investigación DEBE (SHALL) tener un máximo de Consultas, de tokens y de tiempo. Si se agota uno, si el agente está en pausa o si algo no responde, el
Expediente DEBE (SHALL) pasar a la Cola humana con ese motivo.

#### Scenario: Se agota un máximo

- **GIVEN** una Investigación que llega al máximo de Consultas, de tokens o de tiempo, con el agente en pausa o sin respuesta
- **WHEN** se detiene
- **THEN** espera a una persona, el motivo lo explica y no se emite nada

Prueba: `backend/tests/test_research.py::test_every_limit_ends_in_a_person`

#### Scenario: Antes de cada llamada

- **GIVEN** el Kill Switch de la Investigación activado, o su presupuesto agotado
- **WHEN** el workflow pide la siguiente Consulta
- **THEN** no se llama al modelo

Prueba: `backend/tests/test_research.py::test_every_choice_checks_its_switch_and_its_budget`
