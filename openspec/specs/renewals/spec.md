# Especificación: Renovaciones

**Personas:** [Bróker](../../../docs/personas.md#broker), [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter)

## Purpose

Que ninguna póliza venza sin que se haya decidido, con sus siniestros y su prima al día, si se renueva, se cambia o no se renueva.

## Requirements

### Requirement: Vencimientos detectados a tiempo

El sistema DEBE (SHALL) abrir un Expediente de Renovación por cada póliza vigente que vence dentro del plazo de la Compañía, y solo uno por vencimiento.

#### Scenario: Dentro del plazo

- **GIVEN** una póliza a la que le quedan 90 días y otra a la que le quedan 91
- **WHEN** se buscan vencimientos con las reglas de la Compañía A
- **THEN** solo se abre la primera

Prueba: `backend/tests/test_renewals.py::test_the_company_says_when_to_look`

#### Scenario: Buscar dos veces

- **GIVEN** una póliza cuyo vencimiento ya se está revisando
- **WHEN** se vuelve a buscar
- **THEN** no se abre otro Expediente

Prueba: `backend/tests/test_renewals.py::test_each_expiry_is_opened_once`

#### Scenario: Fallo al arrancar

- **GIVEN** un vencimiento cuyo workflow no ha podido arrancar
- **WHEN** se vuelve a buscar
- **THEN** se intenta de nuevo

Prueba: `backend/tests/test_renewals.py::test_a_failed_start_is_tried_again`

### Requirement: Siniestros del periodo

El sistema DEBE (SHALL) contar los siniestros que ocurrieron en el periodo que vence y calcular la Siniestralidad. Los rechazados no cuentan y los derivados a SIU se enseñan aparte.

#### Scenario: Qué cuenta

- **GIVEN** siniestros pagados, abiertos, rechazados, en SIU y de un periodo anterior
- **WHEN** se resumen
- **THEN** solo suman los pagados y los abiertos de este periodo

Prueba: `backend/tests/test_renewals.py::test_only_the_claims_of_the_period_count`

#### Scenario: Dos fuentes

- **GIVEN** un siniestro que consta aquí y en la fuente externa
- **WHEN** se calcula la prima
- **THEN** no se cuenta dos veces

Prueba: `backend/tests/test_renewals.py::test_our_claims_and_the_external_source_are_not_added`

### Requirement: Prima recalculada

El sistema DEBE (SHALL) calcular la prima con la tarifa vigente y los datos de la póliza al día, y NO DEBE (SHALL NOT) suponer un dato que la póliza no guarda.

#### Scenario: Franquicia elegida

- **GIVEN** una póliza con otra de las Franquicias del Ramo
- **WHEN** se renueva
- **THEN** conserva su descuento

Prueba: `backend/tests/test_renewals.py::test_the_chosen_deductible_keeps_its_discount`

#### Scenario: Coberturas de un Suplemento

- **GIVEN** una póliza con dos coberturas añadidas
- **WHEN** se renueva
- **THEN** pagan el mismo recargo que entonces

Prueba: `backend/tests/test_renewals.py::test_coverages_added_by_an_endorsement_keep_their_price`

#### Scenario: Dato que falta

- **GIVEN** una póliza de Life que no guarda si el asegurado fuma
- **WHEN** se abre la Renovación
- **THEN** se pide al bróker y, con su respuesta, decide una persona

Prueba: `backend/tests/test_renewal_flow.py::test_what_the_policy_does_not_keep_is_asked_to_the_broker`

### Requirement: Propuesta según la Compañía

El sistema DEBE (SHALL) proponer renovar igual, cambiar condiciones o no renovar según los criterios de la Compañía, con sus motivos.

#### Scenario: Sin siniestros

- **GIVEN** una póliza sin siniestros y con la prima casi igual
- **WHEN** se evalúa
- **THEN** se propone renovar y sale la Oferta sin una persona

Prueba: `backend/tests/test_renewals.py::test_a_quiet_policy_is_renewed_without_a_person`  
Prueba: `backend/tests/test_renewal_flow.py::test_a_quiet_policy_is_offered_and_renewed_when_the_broker_accepts`

#### Scenario: Dos siniestros

- **GIVEN** una póliza con dos siniestros y una Siniestralidad por encima del límite
- **WHEN** se evalúa
- **THEN** se propone un recargo y una Franquicia mayor

Prueba: `backend/tests/test_renewals.py::test_claims_bring_other_terms`

#### Scenario: Demasiados siniestros

- **GIVEN** una póliza con tres siniestros que suman más de tres primas
- **WHEN** se evalúa
- **THEN** se propone no renovar, con la prima que saldría si alguien decide lo contrario

Prueba: `backend/tests/test_renewals.py::test_too_many_claims_propose_not_to_renew`

#### Scenario: Otra Compañía

- **GIVEN** la misma póliza con las reglas de la Compañía B
- **WHEN** se evalúa
- **THEN** la propuesta es la de sus criterios

Prueba: `backend/tests/test_renewals.py::test_each_company_has_its_own_criteria`

#### Scenario: Ramo retirado

- **GIVEN** una póliza de un Ramo que la Compañía ya no ofrece
- **WHEN** se evalúa
- **THEN** se propone no renovar y la prima sale de las reglas de la póliza

Prueba: `backend/tests/test_renewal_flow.py::test_a_retired_line_is_priced_with_the_rules_of_the_policy`

### Requirement: Lo que decide siempre una persona

Cambiar condiciones, no renovar, una subida o bajada de prima mayor que la automática, o un agente en pausa DEBEN (SHALL) esperar a una persona con Autorización en el Ramo.

#### Scenario: Otras condiciones

- **GIVEN** una propuesta de cambiar condiciones
- **WHEN** nadie la ha firmado
- **THEN** no se envía ninguna Oferta

Prueba: `backend/tests/test_renewal_flow.py::test_other_terms_are_signed_by_a_person`

#### Scenario: Cambio grande de prima

- **GIVEN** una prima que se mueve más de lo que admite la Compañía
- **WHEN** se evalúa
- **THEN** decide una persona

Prueba: `backend/tests/test_renewals.py::test_a_big_change_of_premium_needs_a_person`

#### Scenario: Contra la propuesta

- **GIVEN** una propuesta de no renovar
- **WHEN** alguien la aprueba sin motivo
- **THEN** se rechaza la firma

Prueba: `backend/tests/test_renewal_flow.py::test_not_renewing_is_a_decision_of_a_person`

#### Scenario: 4 ojos

- **GIVEN** una suma que exige dos firmas
- **WHEN** firma una persona
- **THEN** la Oferta no sale hasta que firma otra

Prueba: `backend/tests/test_renewal_flow.py::test_a_big_sum_needs_two_signatures`

#### Scenario: Kill Switch

- **GIVEN** el agente del Ramo en pausa
- **WHEN** se evalúa una póliza sin siniestros
- **THEN** decide una persona

Prueba: `backend/tests/test_renewal_flow.py::test_a_paused_agent_does_not_offer_by_itself`

### Requirement: Plazo legal para no renovar

El sistema NO DEBE (SHALL NOT) dejar de renovar una póliza vigente con menos de dos meses por delante.

#### Scenario: Fuera de plazo

- **GIVEN** una póliza a la que le quedan 40 días
- **WHEN** una persona decide no renovarla
- **THEN** se rechaza y se le dice qué día acabó el plazo

Prueba: `backend/tests/test_renewal_flow.py::test_with_less_than_two_months_it_is_too_late_not_to_renew`

#### Scenario: Póliza ya vencida

- **GIVEN** una póliza que venció sin decisión
- **WHEN** una persona abre su Renovación
- **THEN** solo puede cerrarla: no se cubre hacia atrás

Prueba: `backend/tests/test_renewal_flow.py::test_an_expired_policy_can_only_be_closed`

### Requirement: Solo se renueva lo que acepta el bróker

El sistema DEBE (SHALL) enviar la propuesta aprobada como Oferta y guardar el periodo nuevo solo si el bróker la acepta. El silencio NO DEBE (SHALL NOT) renovar ni dar de baja.

#### Scenario: Acepta

- **GIVEN** una Oferta de renovación
- **WHEN** el bróker la acepta
- **THEN** el PAS guarda el periodo nuevo con esa prima y esa Franquicia, pendiente de firma

Prueba: `backend/tests/test_renewal_flow.py::test_a_quiet_policy_is_offered_and_renewed_when_the_broker_accepts`

#### Scenario: Prefiere otra Franquicia

- **GIVEN** una Oferta con otras Franquicias
- **WHEN** el bróker elige una
- **THEN** sale otra Oferta con su precio

Prueba: `backend/tests/test_renewal_flow.py::test_the_broker_can_choose_another_deductible`

#### Scenario: No quiere renovar

- **GIVEN** una Oferta de renovación
- **WHEN** el bróker la rechaza
- **THEN** se cierra y la póliza sigue en vigor hasta que vence

Prueba: `backend/tests/test_renewal_flow.py::test_a_no_leaves_the_policy_as_it_is_until_it_expires`

#### Scenario: No contesta

- **GIVEN** una Oferta que caduca
- **WHEN** nadie ha contestado
- **THEN** decide una persona

Prueba: `backend/tests/test_renewal_flow.py::test_silence_goes_to_a_person_and_never_ends_the_policy`

#### Scenario: Oferta y vencimiento

- **GIVEN** una póliza que vence en tres días
- **WHEN** sale la Oferta
- **THEN** no vale más allá del vencimiento

Prueba: `backend/tests/test_renewal_flow.py::test_the_offer_never_outlives_the_policy`

#### Scenario: La póliza cambia

- **GIVEN** un Suplemento firmado después de la Oferta
- **WHEN** el bróker acepta
- **THEN** no se renueva: una persona la vuelve a ofrecer

Prueba: `backend/tests/test_renewal_flow.py::test_a_policy_that_changes_after_the_offer_is_offered_again`

### Requirement: El periodo nuevo entra solo

El PAS DEBE (SHALL) aplicar un periodo firmado al día siguiente de acabar el anterior, y solo una vez.

#### Scenario: Antes de su día

- **GIVEN** una Renovación firmada
- **WHEN** todavía no ha acabado el periodo
- **THEN** siguen las condiciones de antes

Prueba: `backend/tests/test_renewals.py::test_a_signed_renewal_waits_for_its_period`

#### Scenario: Llega su día

- **GIVEN** una Renovación firmada
- **WHEN** acaba el periodo
- **THEN** la póliza tiene las condiciones nuevas y su prima está por cobrar

Prueba: `backend/tests/test_renewals.py::test_the_new_period_starts_by_itself`

#### Scenario: Suplemento entre medias

- **GIVEN** una Renovación firmada
- **WHEN** se firma un Suplemento antes de que empiece
- **THEN** llega también al periodo nuevo

Prueba: `backend/tests/test_renewals.py::test_an_endorsement_reaches_the_coming_period`

#### Scenario: Repetido

- **GIVEN** un periodo ya renovado
- **WHEN** se intenta renovar otra vez
- **THEN** se rechaza

Prueba: `backend/tests/test_renewals.py::test_a_period_is_renewed_once`

#### Scenario: Cobro

- **GIVEN** la prima del periodo nuevo
- **WHEN** se paga con el número de la póliza o de la Renovación
- **THEN** se cobra una sola vez

Prueba: `backend/tests/test_renewals.py::test_the_premium_is_collected_once`

### Requirement: Pantalla y permisos

El sistema DEBE (SHALL) enseñar a suscripción las pólizas que vencen, con sus siniestros, su prima, la propuesta y el estado. El Superusuario las ve sin decidir.

#### Scenario: Quién las ve

- **GIVEN** las sesiones de suscripción, siniestros y Superusuario
- **WHEN** piden las Renovaciones
- **THEN** siniestros recibe un 403 y el Superusuario no puede buscar vencimientos

Prueba: `backend/tests/test_renewals.py::test_who_sees_the_renewals`

#### Scenario: Se pregunta por la propuesta

- **GIVEN** una Renovación con otras condiciones
- **WHEN** una persona pregunta por el Expediente
- **THEN** la IA dispone de la propuesta, los siniestros, la prima, la Franquicia y el último día para no renovar, en frases que se pueden citar

Prueba: `backend/tests/test_questions.py::test_the_facts_tell_what_a_renewal_proposes`

### Requirement: El periodo nuevo conserva el contrato

Una Renovación DEBE (SHALL) durar un año y conservar la forma de pago, las personas y la cuenta de la póliza, con los recibos calculados de nuevo.

#### Scenario: Pago semestral

- **GIVEN** una póliza con pago semestral, otra persona asegurada y una cuenta
- **WHEN** el bróker acepta su Renovación
- **THEN** el periodo nuevo sigue igual, y la cuenta entera no sale del PAS

Prueba: `backend/tests/test_contract.py::test_a_renewal_keeps_the_payment_the_people_and_the_account`  
Prueba: `backend/tests/test_contract.py::test_the_new_period_brings_its_receipts_and_keeps_the_account`

### Requirement: Duraciones distintas de un año

Una póliza de menos de un año NO DEBE (SHALL NOT) renovarse. En una de varios, la Siniestralidad DEBE (SHALL) contar la prima de todos sus años.

#### Scenario: Póliza temporal

- **GIVEN** una póliza de seis meses que vence pronto y otra del 1 de enero al 31 de diciembre
- **WHEN** se buscan vencimientos
- **THEN** solo se abre la segunda

Prueba: `backend/tests/test_contract.py::test_a_temporary_policy_simply_ends`

#### Scenario: Tres años

- **GIVEN** una póliza de Life de tres años
- **WHEN** se renueva
- **THEN** los siniestros se comparan con tres primas y la edad sube tres años

Prueba: `backend/tests/test_contract.py::test_several_years_count_in_the_claims_ratio_and_in_the_age`

### Requirement: Las coberturas que cambió el bróker conservan su precio

La Renovación DEBE (SHALL) calcular la prima con las coberturas que el bróker quitó o añadió en su Oferta, con los precios de las reglas de hoy.

#### Scenario: Una cobertura quitada

- **GIVEN** una póliza sin una cobertura que el bróker quitó
- **WHEN** se calcula su Renovación
- **THEN** la prima lleva el mismo descuento, y una póliza que nunca la tuvo paga lo de siempre

Prueba: `backend/tests/test_offer_changes.py::test_a_renewal_keeps_the_price_of_the_covers_it_has`
