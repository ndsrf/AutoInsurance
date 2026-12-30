## ADDED Requirements

### Requirement: Las palabras de las reglas se entienden

Cuando una regla mira un texto libre, el agente de Encaje DEBE (SHALL) decir cuáles de las palabras de la Compañía lo describen. El Motor de reglas DEBE (SHALL) decidir con esa respuesta y con lo que está escrito, y si
el resultado o la prima cambian NO DEBE (SHALL NOT) decidir solo: lo hace una persona, que ve la diferencia.

#### Scenario: Las dos lecturas coinciden

- **GIVEN** una oficina dentro de apetito, o un «Taller de pirotecnia»
- **WHEN** se evalúa
- **THEN** se aprueba o se rechaza sin intervención, como antes

Prueba: `backend/tests/test_fitting.py::test_when_words_and_meaning_agree_nothing_changes`

#### Scenario: Una exclusión con otras palabras

- **GIVEN** la actividad «Venta de petardos» y la exclusión «pirotecnia»
- **WHEN** se evalúa
- **THEN** espera a una persona con la propuesta de rechazo

Prueba: `backend/tests/test_fitting.py::test_an_exclusion_said_in_other_words_reaches_a_person`

#### Scenario: Una exclusión que se niega

- **GIVEN** la actividad «Oficina de minería, sin explosivos»
- **WHEN** se evalúa
- **THEN** no se rechaza sola: decide una persona, que ve qué palabra aparece

Prueba: `backend/tests/test_fitting.py::test_naming_an_exclusion_to_deny_it_does_not_reject`

#### Scenario: El precio

- **GIVEN** la actividad «Oficina de ventas, sin almacén»
- **WHEN** se calcula la prima
- **THEN** es la de oficina, y la confirma una persona

Prueba: `backend/tests/test_fitting.py::test_the_price_follows_the_meaning_and_a_person_confirms_it`

#### Scenario: Una pregunta que depende de la actividad

- **GIVEN** una Compañía que pregunta por la cocina a los restaurantes
- **WHEN** llega un «Bar de tapas»
- **THEN** también se le pregunta

Prueba: `backend/tests/test_fitting.py::test_a_question_depends_on_the_meaning`

### Requirement: Sin respuesta del Encaje decide una persona

Si el agente de Encaje está en pausa, falla o contesta algo que no está en la lista, el Expediente DEBE (SHALL) esperar a una persona. Un texto igual a una palabra de las reglas NO DEBE (SHALL NOT) preguntarse.

#### Scenario: En pausa

- **GIVEN** el Kill Switch del Encaje activado
- **WHEN** entra una solicitud con un texto que las reglas no nombran
- **THEN** espera a una persona y el motivo dice que la IA no ha respondido

Prueba: `backend/tests/test_fitting.py::test_the_agent_in_pause_sends_the_case_to_a_person`

#### Scenario: Una palabra inventada

- **GIVEN** una respuesta con una palabra que no está en la lista, o repetida
- **WHEN** se lee
- **THEN** cuenta como no contestada

Prueba: `backend/tests/test_fitting.py::test_an_answer_out_of_the_list_is_no_answer`

#### Scenario: Una persona escribe la palabra de las reglas

- **GIVEN** un Expediente parado por la actividad «Bufete de abogados»
- **WHEN** una persona la corrige por «Oficina»
- **THEN** no se vuelve a preguntar y se puede aprobar

Prueba: `backend/tests/test_fitting.py::test_a_person_sees_what_the_agent_understood`
