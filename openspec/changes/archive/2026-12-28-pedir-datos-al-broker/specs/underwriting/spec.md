## MODIFIED Requirements

### Requirement: Sin datos no hay prima

Si falta un dato que la tarifa necesita, el sistema NO DEBE (SHALL NOT) suponerlo: deja la prima sin calcular y no permite
aprobar hasta que el bróker lo aporta o una persona lo introduce.

#### Scenario: Falta saber si fuma

- **GIVEN** una solicitud de Life sin el dato de fumador
- **WHEN** se evalúa
- **THEN** no hay prima, no se consulta la tabla actuarial y no se puede aprobar; al introducirlo se calcula y se puede aprobar

Prueba: `backend/tests/test_product.py::test_a_missing_smoker_answer_is_asked_for`

## ADDED Requirements

### Requirement: Petición de datos al bróker

El sistema DEBE (SHALL) reunir en una sola petición los datos críticos que faltan, con la referencia del Expediente. En Property
y Life DEBE (SHALL) enviarla sin intervención si no hay ninguna otra duda, y una sola vez; en otro caso la envía una persona.

#### Scenario: Solo faltan datos

- **GIVEN** una solicitud de Life que deja sin contestar si fuma y no tiene más dudas
- **WHEN** se evalúa
- **THEN** la petición sale sola y el Expediente queda en `WAITING_BROKER`, fuera de la Cola humana

Prueba: `backend/tests/test_requests.py::test_only_missing_data_is_asked_for_automatically`

#### Scenario: Hay otra duda

- **GIVEN** una solicitud a la que le falta un dato y que además tiene antecedentes médicos, otro formato o un prompt injection
- **WHEN** se evalúa
- **THEN** no sale ninguna petición y espera a una persona

Prueba: `backend/tests/test_requests.py::test_any_other_doubt_needs_a_person_first`

#### Scenario: Kill Switch

- **GIVEN** el agente en pausa
- **WHEN** falta un dato
- **THEN** no sale ninguna petición automática

Prueba: `backend/tests/test_requests.py::test_kill_switch_stops_automatic_requests`

#### Scenario: Petición de una persona

- **GIVEN** un Expediente en la Cola humana
- **WHEN** quien lo atiende elige qué datos pedir
- **THEN** el bróker recibe una petición con esos datos y su mensaje, y el Expediente pasa a esperar

Prueba: `backend/tests/test_requests.py::test_a_person_chooses_what_to_ask`

### Requirement: Espera al bróker

Mientras espera, el Expediente DEBE (SHALL) admitir correcciones y decisiones de una persona, y DEBE (SHALL) volver a la Cola
humana cuando llega la respuesta, cuando una persona completa los datos pedidos o cuando vence el plazo.

#### Scenario: Vence el plazo

- **GIVEN** una petición sin respuesta
- **WHEN** vence el plazo
- **THEN** el Expediente vuelve a la Cola humana y el motivo lo dice

Prueba: `backend/tests/test_requests.py::test_a_silent_broker_returns_the_case_to_the_queue`

#### Scenario: Contesta por teléfono

- **GIVEN** un Expediente que espera al bróker
- **WHEN** una persona escribe los datos pedidos
- **THEN** se recalcula, vuelve a la Cola humana y se puede aprobar

Prueba: `backend/tests/test_requests.py::test_a_phone_answer_is_typed_in`

### Requirement: La respuesta la confirma una persona

Los datos de una respuesta DEBEN (SHALL) rellenar lo que faltaba y aclarar lo dudoso, con su cita. Tras una respuesta el Expediente NO DEBE
(SHALL NOT) decidirse sin intervención, y las firmas necesarias se calculan de nuevo.

#### Scenario: Responde solo lo que falta

- **GIVEN** una petición del dato de fumador
- **WHEN** el bróker contesta con ese dato
- **THEN** se calcula la prima y el Expediente vuelve a la Cola humana para que alguien lo confirme

Prueba: `backend/tests/test_requests.py::test_a_reply_fills_the_gap_and_a_person_confirms`

#### Scenario: Contradice un dato fiable

- **GIVEN** una respuesta con un capital distinto del que decía la solicitud
- **WHEN** se une al Expediente
- **THEN** se conserva el primero y no se puede aprobar hasta que una persona elija cuál vale

Prueba: `backend/tests/test_requests.py::test_a_contradiction_blocks_until_someone_chooses`

#### Scenario: Una suma que obliga a 4 ojos

- **GIVEN** una solicitud de Property sin suma asegurada
- **WHEN** la respuesta dice 12.500.000 EUR
- **THEN** hacen falta dos firmas

Prueba: `backend/tests/test_requests.py::test_a_late_sum_still_needs_four_eyes`
