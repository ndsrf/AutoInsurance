# Especificación: Suscripción de Property y Life

## Purpose

Decidir con el Motor de reglas si una solicitud de Property o Life se emite, se rechaza o pasa a una persona, y emitir en el PAS una Póliza sin firmar.

## Requirements

### Requirement: Aprobación y rechazo automáticos

El Motor de reglas DEBE (SHALL) emitir sin intervención solo las solicitudes dentro de apetito y con datos fiables, y rechazar las excluidas.

#### Scenario: Property dentro de apetito

- **GIVEN** una oficina con todos los datos verificados y suma inferior a 3.000.000 EUR
- **WHEN** el workflow termina
- **THEN** el PAS recibe la póliza y el Expediente queda en `PENDING_SIGNATURE`

Prueba: `backend/tests/test_workflows.py::test_property_auto_approval_goes_to_pas_pending_signature`

#### Scenario: Actividad excluida

- **GIVEN** una solicitud de fabricación de pirotecnia
- **WHEN** el workflow la evalúa
- **THEN** queda en `REJECTED`, se avisa al bróker y no se crea póliza

Prueba: `backend/tests/test_workflows.py::test_auto_reject_notifies_and_never_reaches_pas`

#### Scenario: Zona sin cobertura

- **GIVEN** una dirección marcada sin cobertura
- **WHEN** se evalúa
- **THEN** la decisión es rechazo automático

Prueba: `backend/tests/test_rules.py::test_property_routes`

### Requirement: Límites que obligan a revisar

Una solicitud DEBE (SHALL) pasar a la Cola humana si supera 3.000.000 EUR en Property o 300.000 EUR de capital en Life, o si presenta una señal de riesgo que las reglas no resuelven.

#### Scenario: Señales en Property

- **GIVEN** una suma de 3.000.001 EUR, un año que difiere de Catastro en más de dos, una dirección desconocida o riesgo alto de inundación
- **WHEN** se evalúa
- **THEN** pasa a revisión humana

Prueba: `backend/tests/test_rules.py::test_property_routes`

#### Scenario: Señales en Life

- **GIVEN** un capital de 300.001 EUR, antecedentes médicos o un índice de masa corporal de 30
- **WHEN** se evalúa
- **THEN** pasa a revisión humana; con 71 años se rechaza

Prueba: `backend/tests/test_rules.py::test_life_routes`

### Requirement: Confianza mínima en datos críticos

Un dato crítico con confianza inferior a la mínima (0,90 en Property) DEBE (SHALL) impedir la decisión automática, incluida la de rechazo.

#### Scenario: Límite inclusivo

- **GIVEN** la cubierta leída con 0,90 o con 0,89
- **WHEN** se evalúa
- **THEN** con 0,90 se aprueba y con 0,89 va a revisión

Prueba: `backend/tests/test_rules.py::test_confidence_threshold_is_inclusive`

#### Scenario: Exclusión dudosa

- **GIVEN** una actividad excluida leída con 0,6
- **WHEN** se evalúa
- **THEN** va a revisión y no se rechaza sola

Prueba: `backend/tests/test_rules.py::test_doubtful_exclusion_is_not_auto_rejected`

### Requirement: Cita verificada

Un valor sin Cita verificada en la página indicada DEBE (SHALL) quedar con confianza 0.

#### Scenario: Cifra inventada

- **GIVEN** un modelo que devuelve una suma asegurada que la cita no respalda
- **WHEN** se verifica la respuesta
- **THEN** el campo queda sin verificar y con confianza 0

Prueba: `backend/tests/test_agent.py::test_invented_figures_are_discarded`

### Requirement: Decisión humana

El workflow DEBE (SHALL) validar rol, justificación y firmas antes de aceptar una decisión, y exigir 4 ojos cuando la suma supere 10.000.000 EUR en Property.

#### Scenario: Aprobación con prima ajustada

- **GIVEN** una solicitud de Life en la Cola humana
- **WHEN** una suscriptora aprueba con otra prima y justificación
- **THEN** la póliza se emite con esa prima y actuando en su nombre; un rol de siniestros o un rechazo sin justificar se rechazan

Prueba: `backend/tests/test_workflows.py::test_human_approval_acts_on_behalf_of_the_underwriter`

#### Scenario: Alta suma

- **GIVEN** una solicitud de 12.500.000 EUR
- **WHEN** la misma persona intenta firmar dos veces
- **THEN** la segunda firma se rechaza y la póliza solo se emite con otra persona

Prueba: `backend/tests/test_workflows.py::test_high_sum_needs_two_different_underwriters`

### Requirement: Plazo de la revisión

Al vencer el SLA (4 h en Property, 8 h en Life) el sistema DEBE (SHALL) registrar el incumplimiento y mantener abierto el Expediente.

#### Scenario: SLA vencido

- **GIVEN** un Expediente en cola con un SLA de prueba de 1 segundo
- **WHEN** vence el plazo
- **THEN** se registra `SLA_BREACHED` y todavía se puede aprobar

Prueba: `backend/tests/test_workflows.py::test_sla_breach_is_recorded_and_the_case_stays_open`

### Requirement: Condiciones del Registro de producto

El workflow DEBE (SHALL) calcular la prima y emitir la póliza con las tasas, coberturas y Franquicia de la versión de
producto fijada al empezar.

#### Scenario: Emisión con la versión activa

- **GIVEN** una versión de Property con otra Franquicia y otras coberturas
- **WHEN** se aprueba una solicitud
- **THEN** el PAS recibe esas coberturas, esa Franquicia y el número de versión

Prueba: `backend/tests/test_product.py::test_policy_is_issued_with_the_active_product`

### Requirement: Sin datos no hay prima

Si falta un dato que la tarifa necesita, el sistema NO DEBE (SHALL NOT) suponerlo: deja la prima sin calcular y no permite
aprobar hasta que el bróker lo aporta o una persona lo introduce.

#### Scenario: Falta saber si fuma

- **GIVEN** una solicitud de Life sin el dato de fumador
- **WHEN** se evalúa
- **THEN** no hay prima, no se consulta la tabla actuarial y no se puede aprobar; al introducirlo se calcula y se puede aprobar

Prueba: `backend/tests/test_product.py::test_a_missing_smoker_answer_is_asked_for`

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

### Requirement: Cambiar los datos anula la prima ajustada

Al corregir datos o recibir respuesta del bróker, el sistema DEBE (SHALL) descartar las firmas y la prima ajustada.

#### Scenario: Corrección después de ajustar

- **GIVEN** una prima ajustada con una firma
- **WHEN** se corrige un dato
- **THEN** la prima ajustada no se aplica

Prueba: `backend/tests/test_model_review.py::test_correction_discards_the_signed_premium_adjustment`
