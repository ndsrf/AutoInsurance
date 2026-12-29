## ADDED Requirements

### Requirement: Modelos simulados con defectos

El sistema DEBE (SHALL) ofrecer Modelos simulados que fallan de una forma conocida y se eligen por agente. Lo que inventen NO DEBE (SHALL NOT) darse por verificado si la cita no lo contiene.

#### Scenario: Uno en cada paso

- **GIVEN** la Ingesta con un modelo y la Interpretación con otro
- **WHEN** se lee una carta
- **THEN** cada paso usa el suyo y consta cuál

Prueba: `backend/tests/test_models.py::test_each_agent_can_have_its_own_simulated_model`

#### Scenario: El que inventa

- **GIVEN** el modelo `inventor` en la Interpretación
- **WHEN** se lee una carta
- **THEN** ninguna cifra ni texto inventado queda verificado

Prueba: `backend/tests/test_models.py::test_code_rejects_what_the_inventor_says`

#### Scenario: Fuera de la lista

- **GIVEN** el modelo `inventor` en la Clasificación y en la Investigación
- **WHEN** propone un tipo sin cita y una Consulta que no existe
- **THEN** ninguno de los dos se acepta

Prueba: `backend/tests/test_models.py::test_the_inventor_cannot_leave_the_closed_lists`

#### Scenario: Caído

- **GIVEN** el modelo `caido`
- **WHEN** se lee una carta
- **THEN** contesta el de reserva y el fallo queda anotado

Prueba: `backend/tests/test_models.py::test_when_the_model_is_down_the_fallback_answers`

#### Scenario: En el Golden Dataset

- **GIVEN** un modelo que duda, se deja datos o inventa
- **WHEN** se evalúa
- **THEN** no la supera, y ningún caso acaba aprobado sin deber

Prueba: `backend/tests/test_models.py::test_a_flawed_simulated_model_fails_the_golden_dataset`

### Requirement: Modo de pruebas

Con el Modo de pruebas encendido, Gobierno IA DEBE (SHALL) poder poner un Modelo simulado o local en un agente sin pasar por el Golden Dataset. La versión activa y sus umbrales NO DEBEN (SHALL NOT) cambiar, y el portal DEBE (SHALL)
avisarlo a todos los roles. Apagado, o con `MOCK_LLM=false`, NO DEBE (SHALL NOT) tener efecto.

#### Scenario: Empezar y terminar

- **GIVEN** un agente con su versión activa
- **WHEN** se prueba un modelo y se termina la prueba
- **THEN** los Expedientes nuevos lo usan mientras dura, la activa es la misma y la auditoría recoge las dos cosas

Prueba: `backend/tests/test_models.py::test_a_trial_replaces_the_active_version_without_changing_it`

#### Scenario: Apagado

- **GIVEN** un modelo que quedó en pruebas
- **WHEN** se arranca sin el Modo de pruebas
- **THEN** se usa la versión activa y no se puede empezar otra prueba

Prueba: `backend/tests/test_models.py::test_without_the_playground_nothing_unproven_gets_in`

#### Scenario: Umbrales relajados

- **GIVEN** un borrador con la confianza mínima a 0
- **WHEN** se pone en pruebas
- **THEN** rigen los umbrales de la versión activa

Prueba: `backend/tests/test_models.py::test_a_trial_keeps_the_limits_of_the_active_version`

#### Scenario: Aprobar otra cosa mientras tanto

- **GIVEN** la Ingesta con un modelo en pruebas
- **WHEN** se evalúa un borrador de Property
- **THEN** se compara con las versiones activas

Prueba: `backend/tests/test_models.py::test_an_evaluation_compares_with_the_active_version_not_with_the_trial`

#### Scenario: Promocionar uno simulado

- **GIVEN** un borrador con un Modelo simulado que supera la evaluación
- **WHEN** se intenta promocionar
- **THEN** se rechaza

Prueba: `backend/tests/test_models.py::test_a_simulated_model_is_never_promoted`

### Requirement: Modelos locales

Un agente DEBE (SHALL) poder usar un Modelo local de Ollama, también con los demás simulados. Si falla, el texto NO DEBE (SHALL NOT) enviarse a otro proveedor ni contestarlo un Modelo simulado.

#### Scenario: Solo un agente

- **GIVEN** un agente con un Modelo local y `MOCK_LLM=true`
- **WHEN** se lee un documento
- **THEN** contesta Ollama, con el esquema de la respuesta y sitio para el documento entero

Prueba: `backend/tests/test_models.py::test_a_local_model_answers_even_if_the_others_are_simulated`

#### Scenario: Falla

- **GIVEN** un Modelo local que no está, se corta o es de la nube, y una clave de otro proveedor
- **WHEN** se lee un documento
- **THEN** falla con el motivo y no se llama al otro proveedor

Prueba: `backend/tests/test_models.py::test_a_local_model_that_fails_does_not_send_the_text_elsewhere`

#### Scenario: Promoción

- **GIVEN** un borrador con un Modelo local que supera la evaluación
- **WHEN** lo promociona otra persona
- **THEN** queda activo, porque ha leído el prompt de verdad

Prueba: `backend/tests/test_models.py::test_a_local_model_that_passes_can_be_promoted`
