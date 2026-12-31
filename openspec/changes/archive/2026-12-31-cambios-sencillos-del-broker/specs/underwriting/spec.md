## ADDED Requirements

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

## MODIFIED Requirements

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
