## MODIFIED Requirements

### Requirement: Solicitud escrita en el correo

Un correo de un bróker sin PDF y sin referencia DEBE (SHALL) abrir un Expediente con su texto, que se guarda como documento. Pasa los
mismos controles de remitente que cualquier otro, y su Expediente DEBE (SHALL) esperar a una persona.

#### Scenario: Correo sin adjunto

- **GIVEN** un correo de un bróker registrado con los datos de Property, Life, Suplemento o siniestro en el texto
- **WHEN** llega a `/ingest/email`
- **THEN** abre un Expediente de ese tipo, con todos los datos críticos y su cita

Prueba: `backend/tests/test_steps.py::test_an_email_without_a_pdf_opens_a_case`

#### Scenario: Lo confirma una persona

- **GIVEN** una solicitud sin PDF que las reglas aprobarían
- **WHEN** se procesa
- **THEN** queda en la Cola humana y el motivo dice que llegó solo por correo

Prueba: `scripts/run_demo.py`

#### Scenario: Datos en un correo reenviado

- **GIVEN** un correo del bróker que reenvía debajo el de su cliente
- **WHEN** abre un Expediente
- **THEN** el texto reenviado también cuenta

Prueba: `backend/tests/test_steps.py::test_forwarded_text_counts_in_a_new_request`

#### Scenario: Correo que no se puede leer

- **GIVEN** un correo sin PDF vacío o demasiado largo
- **WHEN** llega
- **THEN** se responde 422 con el motivo y no se guarda nada

Prueba: `backend/tests/test_steps.py::test_an_email_that_is_not_a_request_is_rejected`

#### Scenario: Correo sin autenticar

- **GIVEN** una solicitud sin PDF que no supera DMARC
- **WHEN** llega
- **THEN** se responde 403

Prueba: `backend/tests/test_steps.py::test_an_email_without_a_pdf_passes_the_same_checks`

## ADDED Requirements

### Requirement: Correo sin referencia unido por sus pistas

Un correo sin nuestra referencia DEBE (SHALL) unirse solo a un Expediente abierto del mismo bróker cuando es el único que coincide por
DNI o NIF, o por la Referencia del bróker, y el correo trae un dato que ese Expediente esperaba. Un DNI NO DEBE (SHALL NOT) bastar
por sí solo. Lo que diga el correo lo confirma una persona, y el Expediente DEBE (SHALL) anotar por qué se unió.

#### Scenario: DNI y el dato pedido

- **GIVEN** un único Expediente abierto de ese bróker y ese cliente, al que le falta si fuma
- **WHEN** el bróker escribe el DNI y «Fumador: No», sin referencia
- **THEN** se une a ese Expediente, queda anotado el motivo y no se abre otro

Prueba: `backend/tests/test_mails.py::test_a_dni_and_the_awaited_value_join_the_case`

#### Scenario: Solo el DNI

- **GIVEN** un único Expediente abierto de ese cliente
- **WHEN** el correo trae el DNI y ningún dato que se esperara
- **THEN** no se une solo

Prueba: `backend/tests/test_mails.py::test_a_dni_alone_never_joins`

#### Scenario: Cualquier duda

- **GIVEN** varios Expedientes posibles, uno de otro bróker, uno que no esperaba ese dato o una Referencia del bróker distinta
- **WHEN** llega el correo
- **THEN** queda como Correo sin asignar, con el motivo

Prueba: `backend/tests/test_mails.py::test_any_doubt_waits_for_a_person`

#### Scenario: Correo repetido

- **GIVEN** un correo ya unido
- **WHEN** vuelve a llegar el mismo
- **THEN** no se une otra vez

Prueba: `backend/tests/test_mails.py::test_the_same_mail_twice_is_joined_once`

#### Scenario: Confirmación por una persona

- **GIVEN** un correo que se ha unido por el DNI
- **WHEN** se procesa
- **THEN** el Expediente vuelve a la Cola humana y muestra por qué se unió

Prueba: `scripts/run_demo.py`

### Requirement: Correos sin asignar

Un correo de un bróker que no se puede unir con seguridad ni es una solicitud reconocible DEBE (SHALL) guardarse como Correo sin asignar,
con el motivo y los Expedientes posibles, en vez de rechazarse. Una persona DEBE (SHALL) poder unirlo a un Expediente de ese bróker,
abrir uno nuevo o descartarlo con un motivo.

#### Scenario: Se asigna a mano

- **GIVEN** un Correo sin asignar
- **WHEN** una persona elige su Expediente
- **THEN** entra en él como Respuesta del bróker y consta quién lo unió

Prueba: `backend/tests/test_mails.py::test_a_person_assigns_it`

#### Scenario: Expediente de otro bróker

- **GIVEN** un Correo sin asignar
- **WHEN** alguien intenta unirlo a un Expediente de otro bróker
- **THEN** se rechaza y el correo sigue sin asignar

Prueba: `backend/tests/test_mails.py::test_it_is_never_assigned_to_another_broker`

#### Scenario: Es una solicitud nueva

- **GIVEN** un Correo sin asignar
- **WHEN** una persona dice de qué tipo es
- **THEN** se abre un Expediente con su contenido

Prueba: `backend/tests/test_mails.py::test_a_person_opens_a_new_case_with_it`

#### Scenario: Descartado por error

- **GIVEN** un correo descartado
- **WHEN** una persona lo asigna
- **THEN** se recupera

Prueba: `backend/tests/test_mails.py::test_a_discarded_mail_can_be_recovered`

#### Scenario: Solicitud repetida

- **GIVEN** un Expediente abierto de un cliente
- **WHEN** llega sin referencia otra solicitud del mismo tipo y cliente
- **THEN** no se abre un duplicado y decide una persona

Prueba: `backend/tests/test_mails.py::test_a_whole_request_does_not_duplicate_an_open_one`

#### Scenario: Recorrido en el portal

- **GIVEN** un correo que solo trae el DNI de un cliente
- **WHEN** Ana abre «Correos sin asignar»
- **THEN** ve el texto y el Expediente posible, y lo une

Prueba: `e2e/portal.mjs`

### Requirement: Referencia del bróker

La referencia del Expediente la DEBE (SHALL) crear la plataforma. Si el envío trae la del bróker, DEBE (SHALL) guardarse aparte y servir
de pista solo entre los Expedientes de ese bróker.

#### Scenario: Se reconoce

- **GIVEN** un texto con «Nuestra referencia», «N/Ref.» o «Ref. bróker»
- **WHEN** se lee
- **THEN** se obtiene la Referencia del bróker, y nunca una de la plataforma

Prueba: `backend/tests/test_mails.py::test_broker_reference`

#### Scenario: Sirve para unir

- **GIVEN** un Expediente que espera un dato y tiene guardada la Referencia del bróker
- **WHEN** llega un correo con esa referencia y el dato
- **THEN** se une

Prueba: `backend/tests/test_mails.py::test_the_broker_reference_also_joins`
