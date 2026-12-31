# Especificación: Suscripción

**Personas:** [Bróker](../../../docs/personas.md#broker), [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Gobierno IA](../../../docs/personas.md#ai_governance)

## Purpose

Decidir con el Motor de reglas si a una solicitud de cualquier Ramo se le ofrece un precio, se rechaza o pasa a una persona, y emitir en el PAS una Póliza sin firmar cuando el bróker acepta la Oferta.

## Requirements

### Requirement: Aprobación y rechazo automáticos

El Motor de reglas DEBE (SHALL) ofrecer un precio sin intervención solo a las solicitudes dentro de apetito y con datos fiables, y rechazar las excluidas de Property.

#### Scenario: Property dentro de apetito

- **GIVEN** una oficina con todos los datos verificados y suma inferior a 3.000.000 EUR
- **WHEN** se evalúa y el bróker acepta la Oferta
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

- **GIVEN** un capital de 300.001 EUR, antecedentes médicos, un índice de masa corporal de 30, 71 años o una profesión excluida
- **WHEN** se evalúa
- **THEN** pasa a revisión humana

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

El workflow DEBE (SHALL) validar que decide el Responsable, su Autorización, la justificación y las firmas antes de aceptar una decisión, y exigir 4 ojos cuando la suma supere 10.000.000 EUR en Property.

#### Scenario: Aprobación con prima ajustada

- **GIVEN** una solicitud de Life en la Cola humana
- **WHEN** una suscriptora aprueba con otra prima y justificación
- **THEN** la Oferta sale con esa prima y, al aceptarla el bróker, la póliza se emite y actuando en su nombre; un rol de siniestros o un rechazo sin justificar se rechazan

Prueba: `backend/tests/test_workflows.py::test_human_approval_acts_on_behalf_of_the_underwriter`

#### Scenario: Alta suma

- **GIVEN** una solicitud de 12.500.000 EUR
- **WHEN** la misma persona intenta firmar dos veces
- **THEN** la segunda firma se rechaza y la Oferta solo sale con la de otra persona

Prueba: `backend/tests/test_workflows.py::test_high_sum_needs_two_different_underwriters`

### Requirement: Plazo de la revisión

Al vencer el SLA (4 h en Property, 8 h en Life) el sistema DEBE (SHALL) registrar el incumplimiento y mantener abierto el Expediente.

#### Scenario: SLA vencido

- **GIVEN** un Expediente en cola con un SLA de prueba de 1 segundo
- **WHEN** vence el plazo
- **THEN** se registra `SLA_BREACHED` y todavía se puede aprobar

Prueba: `backend/tests/test_workflows.py::test_sla_breach_is_recorded_and_the_case_stays_open`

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

### Requirement: En Life solo rechaza una persona

En Life, una exclusión de las reglas DEBE (SHALL) quedar como propuesta de rechazo en la Cola humana. El sistema NO DEBE (SHALL NOT) rechazar la solicitud sin una persona.

#### Scenario: Edad o profesión excluidas

- **GIVEN** una solicitud de Life con 71 años o con una profesión excluida
- **WHEN** se evalúa
- **THEN** espera a una persona con el motivo «Propuesta de rechazo», y solo se rechaza cuando esa persona lo decide

Prueba: `backend/tests/test_authority.py::test_life_is_never_rejected_without_a_person`

### Requirement: Autorización por persona y ramo

Cada suscriptor DEBE (SHALL) tener un límite de suma asegurada en cada ramo. Con límite 0, o sin límite, NO DEBE (SHALL NOT) decidir, corregir, pedir datos ni reasignar en ese ramo, sea cual sea su rol. Para aprobar, el límite DEBE (SHALL) cubrir la suma entera.

#### Scenario: Un sénior sin autorización en el ramo

- **GIVEN** Carlos, sénior con 25.000.000 EUR en Property y 0 en Life
- **WHEN** intenta actuar sobre un Expediente de Life
- **THEN** la API responde 403 sin llegar al workflow

Prueba: `backend/tests/test_authority.py::test_the_api_refuses_before_reaching_the_workflow`

#### Scenario: Le quitan el límite con el Expediente asignado

- **GIVEN** un Expediente asignado a una persona a la que después se le reduce o se le quita el límite
- **WHEN** intenta decidir
- **THEN** el workflow lee el límite de ese momento y lo rechaza

Prueba: `backend/tests/test_authority.py::test_the_limit_is_read_again_when_deciding`

#### Scenario: Dos firmas no suman

- **GIVEN** una solicitud de 12.500.000 EUR y una suscriptora con límite de 5.000.000 EUR
- **WHEN** se reúnen las dos firmas
- **THEN** cada una es de una persona cuyo límite cubre los 12.500.000 EUR

Prueba: `backend/tests/test_authority.py::test_each_signature_needs_its_own_limit`

#### Scenario: Los datos cambian mientras se firma

- **GIVEN** una firma en curso
- **WHEN** entra antes una corrección de la suma
- **THEN** la firma se rechaza, porque se dio sobre otros datos

Prueba: `backend/tests/test_authority.py::test_a_decision_does_not_cover_data_that_changed_meanwhile`

### Requirement: Reparto por carga

Cada Expediente que espera a una persona DEBE (SHALL) tener un Responsable: quien esté disponible, tenga límite suficiente en el ramo y lleve menos Carga. La Carga DEBE (SHALL) tener en cuenta la dificultad y el plazo de cada Expediente. Solo el Responsable decide, corrige o pide datos.

#### Scenario: Va a quien tiene menos carga

- **GIVEN** varias personas con distinta Carga, límite y disponibilidad
- **WHEN** se reparte un Expediente
- **THEN** le toca a la de menos Carga entre las que pueden llevarlo

Prueba: `backend/tests/test_authority.py::test_the_least_loaded_expert_who_can_gets_it`

#### Scenario: Un caso difícil o urgente pesa más

- **GIVEN** un Expediente con más motivos, dos firmas o el plazo cerca
- **WHEN** se calcula la Carga
- **THEN** cuenta más que uno sencillo

Prueba: `backend/tests/test_authority.py::test_a_hard_or_urgent_case_weighs_more`

#### Scenario: Seis a la vez

- **GIVEN** seis Expedientes de Property y tres personas que pueden llevarlos
- **WHEN** se reparten
- **THEN** cada una recibe dos

Prueba: `backend/tests/test_authority.py::test_cases_are_spread_by_load`

#### Scenario: Otra persona intenta decidir

- **GIVEN** un Expediente asignado a Ana
- **WHEN** Carlos, que también tiene límite, intenta decidirlo
- **THEN** se rechaza y se dice a quién está asignado

Prueba: `backend/tests/test_authority.py::test_only_the_assigned_person_acts`

#### Scenario: Una corrección supera el límite

- **GIVEN** un Expediente asignado a quien puede decidir hasta 5.000.000 EUR
- **WHEN** corrige la suma y pasa de su límite
- **THEN** el Expediente cambia a una persona que sí puede

Prueba: `backend/tests/test_authority.py::test_a_correction_beyond_the_limit_changes_hands`

#### Scenario: Nadie puede llevarlo

- **GIVEN** un Expediente que ninguna persona disponible puede aprobar
- **WHEN** se reparte
- **THEN** queda sin asignar en la Cola humana y nadie lo decide hasta que alguien pueda

Prueba: `backend/tests/test_authority.py::test_without_anyone_able_it_waits_unassigned`

#### Scenario: Fuera del reparto

- **GIVEN** una persona que se marca como no disponible
- **WHEN** entran Expedientes nuevos
- **THEN** no recibe ninguno, y los que ya tenía siguen siendo suyos

Prueba: `backend/tests/test_authority.py::test_someone_away_gets_no_new_cases`

### Requirement: Reasignar un Expediente

Suscripción sénior DEBE (SHALL) poder reasignar un Expediente, con un motivo, solo en los ramos en los que tiene Autorización y solo a quien pueda llevarlo.

#### Scenario: Un sénior lo pasa a otra persona

- **GIVEN** un Expediente de Property asignado a Ana
- **WHEN** Marta, sénior con Autorización en Property, lo reasigna
- **THEN** pasa a otra persona con límite y queda anotado quién lo hizo y por qué; una sénior sin Autorización en Property no puede

Prueba: `backend/tests/test_authority.py::test_a_senior_reassigns_within_their_products`

### Requirement: Los límites los fija quien no decide

Solo Gobierno IA DEBE (SHALL) cambiar un límite, en cualquier área, con un motivo que queda en la auditoría. Nadie cambia el suyo. Una persona solo DEBE (SHALL) tener límite en las áreas de su rol.

#### Scenario: Suscripción intenta cambiar un límite

- **GIVEN** la sesión de Ana o la de Carlos
- **WHEN** intentan cambiar un límite
- **THEN** se responde 403

Prueba: `backend/tests/test_authority.py::test_only_governance_sets_limits_and_never_its_own`

#### Scenario: Cada equipo ve sus límites

- **GIVEN** personas de suscripción, siniestros y Finanzas
- **WHEN** abren la pantalla «Equipo»
- **THEN** cada una ve a quienes comparten su rol, Gobierno IA ve a todas, y no se puede dar un límite en un área ajena al rol

Prueba: `backend/tests/test_authority.py::test_each_person_sees_the_limits_of_their_colleagues`

### Requirement: Investigar una actividad que la tarifa no reconoce

En los Ramos que lo indican, como Property, si la actividad se ha leído con confianza y la tarifa no la reconoce, el workflow DEBE (SHALL) dejar que la Investigación elija
Consultas antes de decidir. NO DEBE (SHALL NOT) investigar si la actividad es conocida, si faltan datos o si el Expediente se va a rechazar.

#### Scenario: Actividad conocida

- **GIVEN** una solicitud de oficinas
- **WHEN** se evalúa
- **THEN** no se hace ninguna Consulta

Prueba: `backend/tests/test_research.py::test_a_known_activity_is_not_researched`

#### Scenario: No serviría de nada

- **GIVEN** una actividad excluida, una zona sin cobertura o un dato de la tarifa sin rellenar
- **WHEN** se evalúa
- **THEN** no se investiga

Prueba: `backend/tests/test_research.py::test_no_research_when_it_would_not_help`

#### Scenario: Se corrige la actividad

- **GIVEN** un Expediente investigado
- **WHEN** una persona corrige la suma y después la actividad
- **THEN** solo se investiga de nuevo al cambiar la actividad

Prueba: `backend/tests/test_research.py::test_research_is_repeated_only_if_its_data_change`

#### Scenario: Qué se puede investigar

- **GIVEN** un Ramo que quiere investigar un campo que no es de texto
- **WHEN** se comprueba su definición
- **THEN** se rechaza

Prueba: `backend/tests/test_old_rules.py::test_only_a_text_field_is_researched`

### Requirement: Las reglas clasifican, no el agente

La actividad solo DEBE (SHALL) quedar clasificada si el catálogo da un único código para la actividad declarada entera, la empresa lo tiene registrado
y consta su ficha con una clase que está en la tarifa. La prima DEBE (SHALL) calcularla el Motor de reglas con esa clase.

#### Scenario: Dos fuentes coinciden

- **GIVEN** un espacio de coworking que consta igual en el registro mercantil y en el catálogo
- **WHEN** termina la Investigación
- **THEN** la prima es la misma que la de una oficina y la Oferta sale sin intervención

Prueba: `backend/tests/test_research.py::test_two_sources_classify_the_activity_and_the_rules_set_the_price`

#### Scenario: El agente deja de mirar algo

- **GIVEN** una Investigación que se salta una fuente o busca con otras palabras
- **WHEN** las reglas concluyen
- **THEN** la actividad queda sin clasificar

Prueba: `backend/tests/test_research.py::test_skipping_a_source_never_helps`

### Requirement: Lo que las reglas no contemplan va a una persona

Una actividad sin clasificar, un peligro, una inspección desfavorable o la falta de una inspección exigida DEBEN (SHALL) llevar el Expediente a la Cola
humana, con el motivo y con lo que contestó cada fuente.

#### Scenario: Actividad peligrosa

- **GIVEN** una empresa que reacondiciona baterías de litio en un edificio con inspección desfavorable
- **WHEN** se evalúa
- **THEN** espera a una persona, que ve el peligro y la inspección y puede aprobar

Prueba: `backend/tests/test_research.py::test_a_hazard_goes_to_a_person_with_what_was_found`

#### Scenario: Inspección exigida y sin consultar

- **GIVEN** una ficha que exige inspección y un agente que no la pide
- **WHEN** las reglas concluyen
- **THEN** el motivo dice que no consta ninguna

Prueba: `backend/tests/test_research.py::test_a_required_inspection_cannot_be_skipped`

#### Scenario: Sin clasificar

- **GIVEN** una actividad que la tarifa no reconoce
- **WHEN** se decide sin clase confirmada
- **THEN** no se aprueba sin intervención

Prueba: `backend/tests/test_research.py::test_an_unclassified_activity_is_not_approved_alone`

### Requirement: Documentos que ve una persona

Un Expediente con un documento médico, un informe o un documento sin reconocer DEBE (SHALL) esperar a una persona, aunque ese documento no
aporte ningún dato.

#### Scenario: Informe sin ningún dato

- **GIVEN** una solicitud que las reglas aprobarían y un documento médico, un informe u otro sin reconocer
- **WHEN** se procesa
- **THEN** queda en la Cola humana y el motivo nombra el documento

Prueba: `backend/tests/test_envelopes.py::test_what_no_field_collects_is_seen_by_a_person`

### Requirement: Condiciones de la Compañía

El workflow DEBE (SHALL) calcular la prima, ofrecerla y emitir la póliza con la fórmula, las coberturas y las Franquicias de la Versión de reglas
fijada al empezar.

#### Scenario: Emisión con las reglas en vigor

- **GIVEN** unas reglas de Property con otra Franquicia y otras coberturas
- **WHEN** se aprueba una solicitud y el bróker acepta la Oferta
- **THEN** el PAS recibe esas coberturas, esa Franquicia y el número de versión

Prueba: `backend/tests/test_product.py::test_policy_is_issued_with_the_active_rules`

### Requirement: Un Expediente empezado antes termina igual

Un Expediente abierto cuando Property y Life tenían su propio workflow DEBE (SHALL) terminar en él y con sus reglas.

#### Scenario: Respuestas ya recibidas

- **GIVEN** un Expediente de Life que ya consultó la tabla actuarial
- **WHEN** se recalcula
- **THEN** da la misma prima y la misma decisión que uno de ahora

Prueba: `backend/tests/test_old_rules.py::test_the_old_answers_of_an_open_case_are_understood`

### Requirement: La póliza se emite solo si el bróker acepta

Una solicitud aprobada, por las reglas o por una persona, DEBE (SHALL) salir como Oferta con su prima, Franquicia, coberturas, fecha de efecto y caducidad. La póliza NO DEBE (SHALL NOT) emitirse hasta que el bróker acepte la última Oferta, y DEBE (SHALL) emitirse con lo que esa Oferta dice.

#### Scenario: Acepta

- **GIVEN** una solicitud dentro de apetito y su Oferta enviada
- **WHEN** el bróker contesta que la acepta
- **THEN** la póliza se emite con la prima y la Franquicia de la Oferta, y antes no consta nada en el PAS

Prueba: `backend/tests/test_offers.py::test_nothing_is_issued_until_the_broker_accepts`

#### Scenario: Rechaza

- **GIVEN** una Oferta enviada
- **WHEN** el bróker dice que no la quiere
- **THEN** el Expediente queda en `OFFER_DECLINED`, sin póliza

Prueba: `backend/tests/test_offers.py::test_a_no_closes_the_case_without_a_policy`

#### Scenario: No contesta

- **GIVEN** una Oferta enviada
- **WHEN** llega su caducidad sin respuesta
- **THEN** el Expediente queda en `OFFER_EXPIRED`, sin póliza, y se avisa al bróker

Prueba: `backend/tests/test_offers.py::test_silence_closes_it_when_the_offer_expires`

#### Scenario: Dos firmas

- **GIVEN** una solicitud que necesita 4 ojos
- **WHEN** solo ha firmado una persona
- **THEN** la Oferta no sale hasta la segunda firma

Prueba: `backend/tests/test_offers.py::test_two_signatures_come_before_the_offer`

#### Scenario: Lo que lee el bróker

- **GIVEN** una Oferta con dos Franquicias posibles
- **WHEN** se escribe el mensaje
- **THEN** dice todo lo que se va a emitir, el precio con la otra Franquicia y hasta cuándo vale

Prueba: `backend/tests/test_offers.py::test_the_message_says_everything_that_will_be_issued`

#### Scenario: Acepta después de la fecha pedida

- **GIVEN** una solicitud cuya fecha de efecto ya ha pasado
- **WHEN** el bróker acepta
- **THEN** la cobertura empieza el día en que acepta

Prueba: `backend/tests/test_offers.py::test_the_cover_never_starts_in_the_past`

### Requirement: El bróker elige otra Franquicia

Si el bróker pide una de las Franquicias de la Oferta, DEBE (SHALL) salir otra Oferta con su precio, sin intervención. NO DEBE (SHALL NOT) emitirse la póliza con esa respuesta, aunque diga que acepta.

#### Scenario: Una de las ofrecidas

- **GIVEN** una Oferta con 150 EUR de Franquicia que admite 500 EUR
- **WHEN** el bróker pide 500 EUR
- **THEN** recibe otra Oferta con su prima, y solo esa se puede aceptar

Prueba: `backend/tests/test_offers.py::test_another_deductible_is_a_new_offer_with_its_price`

#### Scenario: Acepta con otra Franquicia

- **GIVEN** una respuesta que acepta «con» otra de las Franquicias
- **WHEN** se decide qué hacer
- **THEN** sale una Oferta nueva y no se emite la póliza

Prueba: `backend/tests/test_offers.py::test_another_offered_deductible_is_a_new_offer_and_never_a_policy`

### Requirement: Todo lo demás lo ve una persona

Una pregunta, una condición o un cambio que no estén en la lista del Ramo, un documento adjunto, varios mensajes seguidos, una Oferta anterior o cualquier duda DEBEN (SHALL) llevar el Expediente a la Cola humana, con el motivo.

#### Scenario: Solo un sí limpio emite

- **GIVEN** respuestas que aceptan con y sin algo más
- **WHEN** se decide qué hacer
- **THEN** solo emite la que acepta la última Oferta sin añadir nada

Prueba: `backend/tests/test_offers.py::test_only_a_clean_yes_to_the_last_offer_issues`

#### Scenario: Un sí con un cambio

- **GIVEN** una Oferta enviada
- **WHEN** el bróker acepta, pero cambia un dato
- **THEN** espera a una persona, con el dato nuevo ya leído

Prueba: `backend/tests/test_offers.py::test_a_yes_with_a_change_goes_to_a_person_with_the_new_data`

#### Scenario: Una pregunta

- **GIVEN** una respuesta con una pregunta
- **WHEN** quien la atiende la contesta y después el bróker acepta
- **THEN** esa persona registra la aceptación y se emite

Prueba: `backend/tests/test_offers.py::test_a_question_waits_for_a_person_who_records_the_later_yes`

#### Scenario: Habla de una Oferta anterior

- **GIVEN** dos Ofertas enviadas
- **WHEN** el bróker acepta la primera
- **THEN** no se emite

Prueba: `backend/tests/test_offers.py::test_naming_an_old_offer_is_not_accepting_the_last_one`

#### Scenario: Un documento

- **GIVEN** una Oferta enviada
- **WHEN** el bróker contesta con un documento adjunto
- **THEN** lo mira una persona

Prueba: `backend/tests/test_offers.py::test_a_paper_with_the_answer_is_looked_at_by_a_person`

### Requirement: Una persona registra la respuesta o retira la Oferta

Suscripción DEBE (SHALL) poder registrar, con un motivo, lo que el bróker contesta por otra vía, y retirar una Oferta. Lo que registra una persona DEBE (SHALL) valer más que un mensaje que todavía se está leyendo.

#### Scenario: Por teléfono

- **GIVEN** una Oferta sin contestar
- **WHEN** una suscriptora registra que la rechazan
- **THEN** el Expediente se cierra; otro rol, otra Oferta o un registro sin motivo se rechazan

Prueba: `backend/tests/test_offers.py::test_a_person_records_what_the_broker_says_on_the_phone`

#### Scenario: Retirada

- **GIVEN** una Oferta retirada
- **WHEN** el bróker la acepta
- **THEN** no se emite, y el Expediente sigue en la Cola humana

Prueba: `backend/tests/test_offers.py::test_a_withdrawn_offer_cannot_be_accepted`

#### Scenario: A la vez

- **GIVEN** un correo del bróker que se está leyendo
- **WHEN** una persona registra la respuesta
- **THEN** vale lo que registra la persona, y el correo queda en el Expediente

Prueba: `backend/tests/test_offers.py::test_what_a_person_records_wins_over_a_mail_still_being_read`

### Requirement: Duración de la póliza

La póliza DEBE (SHALL) durar lo que pida la solicitud y, si no dice nada, un año. Fuera de los meses que admite el Ramo la ve una persona, y una que no es de vida NO DEBE (SHALL NOT) pasar de diez años.

#### Scenario: Meses admitidos

- **GIVEN** un Ramo que admite de 3 a 12 meses
- **WHEN** se piden 2, 3 o 13
- **THEN** solo la de 3 sigue sin una persona

Prueba: `backend/tests/test_contract.py::test_the_company_says_how_long_a_policy_may_last`

#### Scenario: Fechas imposibles

- **GIVEN** un vencimiento sin fecha de efecto, anterior a ella o a más de diez años
- **WHEN** alguien intenta aprobarla
- **THEN** no puede hasta corregirlo

Prueba: `backend/tests/test_contract.py::test_what_nobody_can_approve`

#### Scenario: Póliza temporal

- **GIVEN** una solicitud de dos meses
- **WHEN** una persona la aprueba
- **THEN** la Oferta cobra dos doceavas partes de la prima anual

Prueba: `backend/tests/test_contract.py::test_a_short_policy_is_seen_by_a_person_and_costs_its_part`

#### Scenario: Sí tardío

- **GIVEN** una fecha de efecto que ya ha pasado
- **WHEN** el bróker acepta
- **THEN** la póliza empieza ese día, dura lo mismo y cuesta lo mismo

Prueba: `backend/tests/test_contract.py::test_accepting_late_moves_the_dates_and_not_the_price`

### Requirement: Prima neta, recargo e impuestos por separado

La Oferta DEBE (SHALL) decir la prima neta, el recargo por fraccionar, cada impuesto, el total y sus recibos. Los recibos DEBEN (SHALL) sumar el total, y la póliza se emite con los de la Oferta aceptada.

#### Scenario: Cualquier importe

- **GIVEN** cualquier prima, duración y forma de pago
- **WHEN** se calculan los recibos
- **THEN** suman el total al céntimo

Prueba: `backend/tests/test_contract.py::test_receipts_always_add_up_to_the_total`

#### Scenario: Pago trimestral

- **GIVEN** una solicitud con pago trimestral y una cuenta
- **WHEN** el bróker acepta la Oferta
- **THEN** el PAS recibe los mismos cuatro recibos, y el correo no enseña la cuenta entera

Prueba: `backend/tests/test_contract.py::test_the_policy_carries_what_the_broker_accepted`

#### Scenario: Forma de pago no ofrecida

- **GIVEN** una Compañía sin pago mensual
- **WHEN** la solicitud lo pide
- **THEN** no se puede aprobar hasta elegir otra

Prueba: `backend/tests/test_contract.py::test_a_payment_the_company_does_not_offer`

#### Scenario: Cuenta errónea

- **GIVEN** un IBAN que no es válido
- **WHEN** se intenta aprobar
- **THEN** hay que corregirlo antes

Prueba: `backend/tests/test_contract.py::test_a_wrong_account_is_corrected_before_offering`

### Requirement: Persona asegurada y beneficiarios

Un seguro de personas DEBE (SHALL) decir a quién se asegura. Si no es el tomador, DEBE (SHALL) constar su NIF y una persona comprueba su consentimiento.

#### Scenario: Otra persona asegurada

- **GIVEN** una empresa que asegura a una empleada
- **WHEN** llega la solicitud
- **THEN** la ve una persona y, al emitir, la póliza lleva su nombre, su NIF y los beneficiarios

Prueba: `backend/tests/test_contract.py::test_another_insured_person_reaches_the_policy`

#### Scenario: Mismo NIF

- **GIVEN** un asegurado con el NIF del tomador y el nombre escrito de otra manera
- **WHEN** se revisa
- **THEN** es la misma persona

Prueba: `backend/tests/test_contract.py::test_the_same_nif_is_the_same_person_however_it_is_written`

#### Scenario: Expediente anterior

- **GIVEN** un Expediente que se leyó sin estos datos
- **WHEN** se revisa
- **THEN** no se le piden

Prueba: `backend/tests/test_contract.py::test_a_case_from_before_is_never_asked_for_the_contract`

### Requirement: El bróker pide cambios que las reglas admiten

Si todo lo que pide el bróker está en la lista de cambios de su Ramo y el resultado se aprueba sin una persona, DEBE (SHALL) salir otra Oferta con el precio recalculado. NO DEBE (SHALL NOT) emitirse la póliza con esa respuesta.

#### Scenario: Varios cambios a la vez

- **GIVEN** una Oferta que las reglas aprobaron
- **WHEN** el bróker acepta si empieza otro día, con otro pago, otra Franquicia y sin una cobertura, todo de la lista
- **THEN** recibe otra Oferta con todo ello y, si la acepta, la póliza se emite con lo que dice

Prueba: `backend/tests/test_offer_changes.py::test_several_small_changes_end_in_a_policy_without_a_person`

#### Scenario: Una sola cosa fuera de la lista

- **GIVEN** una respuesta con un cambio admitido y otro que no lo está
- **WHEN** se decide qué hacer
- **THEN** la ve una persona entera

Prueba: `backend/tests/test_offer_changes.py::test_one_thing_off_the_list_takes_everything_to_a_person`

#### Scenario: El resultado ya no se aprueba solo

- **GIVEN** una cobertura de la lista que sube la prima por encima del límite de la Compañía
- **WHEN** el bróker la pide
- **THEN** decide una persona, con el cambio ya aplicado

Prueba: `backend/tests/test_offer_changes.py::test_a_result_the_rules_would_not_approve_goes_to_a_person`

#### Scenario: La Oferta la aprobó una persona

- **GIVEN** una Oferta que aprobó una persona
- **WHEN** el bróker pide un cambio de la lista
- **THEN** también lo aprueba una persona, sin volver a escribirlo

Prueba: `backend/tests/test_offer_changes.py::test_a_person_sees_the_changes_to_what_a_person_approved`

#### Scenario: El margen de la fecha

- **GIVEN** una Oferta cuya fecha ya se ha movido
- **WHEN** el bróker la vuelve a mover
- **THEN** el margen cuenta desde la fecha que se aprobó, y nunca antes de hoy

Prueba: `backend/tests/test_offer_changes.py::test_the_margin_counts_from_the_date_that_was_approved`

#### Scenario: La duración no cambia

- **GIVEN** una póliza de seis meses
- **WHEN** cambia su fecha de efecto
- **THEN** el vencimiento se mueve con ella

Prueba: `backend/tests/test_offer_changes.py::test_moving_the_start_keeps_the_length`
