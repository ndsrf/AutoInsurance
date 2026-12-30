## MODIFIED Requirements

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

### Requirement: Condiciones de la Compañía

El workflow DEBE (SHALL) calcular la prima, ofrecerla y emitir la póliza con la fórmula, las coberturas y las Franquicias de la Versión de reglas
fijada al empezar.

#### Scenario: Emisión con las reglas en vigor

- **GIVEN** unas reglas de Property con otra Franquicia y otras coberturas
- **WHEN** se aprueba una solicitud y el bróker acepta la Oferta
- **THEN** el PAS recibe esas coberturas, esa Franquicia y el número de versión

Prueba: `backend/tests/test_product.py::test_policy_is_issued_with_the_active_rules`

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

## ADDED Requirements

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

Una condición, una pregunta, otro cambio, un documento adjunto, varios mensajes seguidos, una Oferta anterior o cualquier duda DEBEN (SHALL) llevar el Expediente a la Cola humana, con el motivo.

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
