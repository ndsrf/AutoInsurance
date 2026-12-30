# Especificación: Entrada de solicitudes del bróker

**Personas:** [Bróker](../../../docs/personas.md#broker), [Suscripción](../../../docs/personas.md#underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Finanzas](../../../docs/personas.md#finance), [Operación de la plataforma](../../../docs/personas.md#operator)

## Purpose

Recibir los envíos de los brókeres por correo, SFTP, API de documentos y API JSON, rechazar los que no superan los controles y abrir los Expedientes que correspondan.

## Requirements

### Requirement: Cuatro canales

El sistema DEBE (SHALL) aceptar envíos por correo, SFTP, API de documentos y API JSON y abrir un Expediente por cada envío aceptado,
salvo que traiga varias solicitudes distintas.

#### Scenario: Un envío por cada canal

- **GIVEN** la plataforma arrancada
- **WHEN** se lanzan solicitudes por correo, SFTP, API JSON y API de documentos
- **THEN** cada una abre un Expediente que avanza hasta su estado

Prueba: `scripts/run_demo.py`

### Requirement: Correo autenticado y de un bróker registrado

La entrada de correo DEBE (SHALL) rechazar con 403 los mensajes que no superen SPF, DKIM y DMARC y los de un dominio que no pertenezca a un bróker registrado.

#### Scenario: Falta DMARC

- **GIVEN** un correo con SPF y DKIM correctos y sin DMARC
- **WHEN** llega a `/ingest/email`
- **THEN** se responde 403 y el motivo nombra DMARC

Prueba: `scripts/run_demo.py`

#### Scenario: Remitente desconocido

- **GIVEN** un correo autenticado de un dominio no registrado
- **WHEN** llega a `/ingest/email`
- **THEN** se responde 403

Prueba: `scripts/run_demo.py`

### Requirement: Adjuntos inspeccionados

El sistema DEBE (SHALL) rechazar los adjuntos que no sean un PDF, un PNG o un JPEG legible o que contengan la firma de prueba del
antivirus (EICAR). Las imágenes se convierten a PDF y pasan por OCR.

#### Scenario: Adjunto inválido

- **GIVEN** un fichero que no es PDF, un PDF roto o uno con la cadena EICAR
- **WHEN** se inspecciona
- **THEN** se rechaza como documento no válido

Prueba: `backend/tests/test_agent.py::test_document_inspection`

#### Scenario: PDF dañado por la API

- **GIVEN** un PDF dañado
- **WHEN** se envía a `/ingest/documents`
- **THEN** se responde 422

Prueba: `scripts/run_demo.py`

#### Scenario: Imagen dañada

- **GIVEN** una imagen rota o con la cadena EICAR
- **WHEN** se inspecciona
- **THEN** se rechaza como documento no válido

Prueba: `backend/tests/test_envelopes.py::test_a_broken_or_infected_image_is_rejected`

#### Scenario: Imagen enorme

- **GIVEN** una imagen con más píxeles de los admitidos
- **WHEN** se inspecciona
- **THEN** se rechaza sin llegar a abrirla entera

Prueba: `backend/tests/test_envelopes.py::test_a_huge_image_is_rejected`

### Requirement: Reenvíos sin duplicar

Un envío repetido con la misma Clave de idempotencia DEBE (SHALL) devolver el Expediente ya creado.

#### Scenario: Misma cabecera dos veces

- **GIVEN** un envío JSON de Life con `Idempotency-Key`
- **WHEN** se envía dos veces
- **THEN** las dos respuestas tienen el mismo identificador de Expediente

Prueba: `scripts/run_demo.py`

### Requirement: Entrada estructurada sin IA

Un envío por la API JSON DEBE (SHALL) procesarse sin llamar al Agente de extracción.

#### Scenario: Life por JSON

- **GIVEN** una solicitud de Life aprobable enviada como JSON
- **WHEN** se procesa
- **THEN** llega a `OFFER_SENT` sin ninguna llamada al modelo

Prueba: `scripts/run_demo.py`

### Requirement: Muchos envíos a la vez

El sistema DEBE (SHALL) aceptar más envíos simultáneos que conexiones tiene el gateway, haciendo esperar a los que no
caben, y procesarlos con cualquier número de copias de los workers sin repetir pagos ni archivos.

#### Scenario: Más envíos que conexiones

- **GIVEN** el triple de envíos con clave que conexiones en el pool
- **WHEN** llegan a la vez
- **THEN** todos se aceptan y los que están en curso nunca ocupan más de la mitad del pool

Prueba: `backend/tests/test_scaling.py::test_many_submissions_leave_connections_free`

#### Scenario: Conexiones por proceso

- **GIVEN** un proceso con `DB_POOL_SIZE` conexiones
- **WHEN** necesita más
- **THEN** espera a que se libere una, sin abrir conexiones de más

Prueba: `backend/tests/test_scaling.py::test_each_process_has_a_fixed_number_of_connections`

#### Scenario: Varios PDF a la vez

- **GIVEN** muchos PDF y varios hilos en un mismo proceso
- **WHEN** se inspeccionan y se leen a la vez
- **THEN** se leen todos y el proceso sigue en pie

Prueba: `backend/tests/test_scaling.py::test_concurrent_pdf_reads_do_not_crash_the_process`

#### Scenario: Carga con varias copias

- **GIVEN** la plataforma arrancada, con una o varias copias de los workers
- **WHEN** entran cien Expedientes seguidos
- **THEN** todos terminan, se respeta el Tope diario y cada siniestro y cada historial se paga o archiva una sola vez

Prueba: `scripts/load.py`

### Requirement: Respuesta unida a su Expediente

Un envío que lleva la referencia de un Expediente abierto del mismo bróker DEBE (SHALL) unirse a él, sin abrir otro. Puede traer
texto, uno o varios datos en un PDF o la solicitud completa. La referencia va en el asunto o en el texto del correo, en el nombre del
fichero por SFTP o en el campo `reference` de la API de documentos.

#### Scenario: Responde con texto

- **GIVEN** un Expediente que espera al bróker
- **WHEN** llega un correo suyo con la referencia en el asunto y sin adjunto
- **THEN** el dato entra en el mismo Expediente, con la cita del correo

Prueba: `scripts/run_demo.py`

#### Scenario: Responde con la solicitud completa

- **GIVEN** un Expediente que espera al bróker
- **WHEN** llega la solicitud entera por correo con su referencia
- **THEN** se une al mismo Expediente y se puede ver junto a la primera

Prueba: `scripts/run_demo.py`

#### Scenario: Otro bróker

- **GIVEN** la referencia de un Expediente ajeno
- **WHEN** la usa otro bróker
- **THEN** se rechaza con la misma respuesta que si no existiera

Prueba: `scripts/run_demo.py`

#### Scenario: Texto citado

- **GIVEN** una respuesta que arrastra debajo el correo de la petición
- **WHEN** se lee
- **THEN** solo cuenta lo que ha escrito el bróker

Prueba: `backend/tests/test_requests.py::test_the_quoted_request_is_not_an_answer`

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

- **GIVEN** un texto en el que el bróker dice cómo llama a su solicitud
- **WHEN** se lee
- **THEN** se obtiene la Referencia del bróker, y nunca una de la plataforma

Prueba: `backend/tests/test_mails.py::test_broker_reference`

#### Scenario: Sirve para unir

- **GIVEN** un Expediente que espera un dato y tiene guardada la Referencia del bróker
- **WHEN** llega un correo con esa referencia y el dato
- **THEN** se une

Prueba: `backend/tests/test_mails.py::test_the_broker_reference_also_joins`

### Requirement: Escribir el correo en el simulador

El Simulador Demo DEBE (SHALL) dejar escribir el asunto y el texto de un correo, con PDF o sin él, y ofrecer un ejemplo de cada tipo que ve
quien lo usa.

#### Scenario: Probar con un texto propio

- **GIVEN** el ejemplo de Property cambiado a mano y «Sin adjunto»
- **WHEN** se envía
- **THEN** se abre un Expediente y se ve lo que se ha entendido junto al texto

Prueba: `e2e/portal.mjs`

#### Scenario: Ejemplos según quién mira

- **GIVEN** una suscriptora y una tramitadora de siniestros
- **WHEN** abren el simulador
- **THEN** cada una tiene solo ejemplos de los tipos que puede ver

Prueba: `backend/tests/test_steps.py::test_the_example_emails_are_of_the_kinds_you_can_see`

### Requirement: Varios documentos en un envío

El correo, la API de documentos y SFTP DEBEN (SHALL) aceptar varios documentos en un mismo envío y abrir con ellos un solo Expediente. Por
SFTP, una carpeta es un Envío. Cada Envío DEBE (SHALL) respetar un máximo de 10 documentos, 100 páginas y 40 MB en total.

#### Scenario: Cinco documentos

- **GIVEN** una solicitud con otros cuatro documentos
- **WHEN** llegan en el mismo envío
- **THEN** se abre un Expediente que los guarda todos, cada uno con su tipo

Prueba: `backend/tests/test_envelopes.py::test_five_documents_open_one_case`

#### Scenario: Por SFTP, correo y API

- **GIVEN** la plataforma arrancada
- **WHEN** llega una solicitud con otros documentos en una carpeta o por la API
- **THEN** queda un solo Expediente con todos

Prueba: `scripts/run_demo.py`

#### Scenario: Una carpeta

- **GIVEN** una carpeta con varios ficheros
- **WHEN** el vigilante la recoge
- **THEN** los envía juntos, una sola vez

Prueba: `backend/tests/test_envelopes.py::test_a_folder_is_one_envelope`

#### Scenario: Carpeta a medio copiar

- **GIVEN** una carpeta en la que todavía entran ficheros
- **WHEN** el vigilante la ve
- **THEN** espera a que deje de cambiar

Prueba: `backend/tests/test_envelopes.py::test_a_folder_still_being_copied_waits`

#### Scenario: Demasiado grande

- **GIVEN** un envío que pasa del máximo de documentos, de páginas o de tamaño
- **WHEN** llega
- **THEN** se rechaza con el límite en el aviso y no se guarda nada

Prueba: `backend/tests/test_envelopes.py::test_an_envelope_has_limits`

#### Scenario: Un fichero dañado

- **GIVEN** un envío con un fichero que no se puede abrir
- **WHEN** llega
- **THEN** se rechaza entero y el aviso nombra el fichero

Prueba: `backend/tests/test_envelopes.py::test_one_bad_document_rejects_the_whole_envelope`

#### Scenario: Documento repetido

- **GIVEN** un envío con el mismo documento dos veces
- **WHEN** llega
- **THEN** cuenta una sola vez

Prueba: `backend/tests/test_envelopes.py::test_the_same_document_twice_counts_once`

#### Scenario: Respuesta con varios documentos

- **GIVEN** un Expediente abierto
- **WHEN** el bróker contesta con su referencia y varios documentos
- **THEN** se unen todos a él

Prueba: `backend/tests/test_envelopes.py::test_a_reply_may_bring_several_documents`

### Requirement: Dos solicitudes en un envío

Un Envío con dos solicitudes distintas NO DEBE (SHALL NOT) abrir ningún Expediente por su cuenta. DEBE (SHALL) quedar en Correos sin asignar
con un reparto propuesto, y una persona lo confirma o lo cambia. Dos solicitudes son la misma solo si son del mismo tipo, coinciden en el cliente o la
póliza y no se contradicen en lo que las identifica. Un documento que no se sabe de quién es se queda sin repartir.

#### Scenario: Propuesta

- **GIVEN** un correo con una solicitud de Life, un parte de siniestro y un cuestionario médico
- **WHEN** llega
- **THEN** no se abre nada y la propuesta pone el cuestionario con su cliente

Prueba: `backend/tests/test_envelopes.py::test_two_requests_wait_with_a_proposal`

#### Scenario: Cuándo son la misma

- **GIVEN** dos solicitudes del mismo tipo
- **WHEN** se comparan
- **THEN** basta con que difieran en un dato que las identifica para que sean dos

Prueba: `backend/tests/test_envelopes.py::test_two_applications_are_the_same_only_if_nothing_differs`

#### Scenario: Dueño desconocido

- **GIVEN** un documento que no nombra a ninguno de los clientes
- **WHEN** se propone el reparto
- **THEN** se queda sin repartir y lo coloca una persona

Prueba: `backend/tests/test_envelopes.py::test_a_supporting_document_goes_to_its_customer_or_waits`

#### Scenario: Cada área, lo suyo

- **GIVEN** un envío con una solicitud de suscripción y un siniestro
- **WHEN** cada área confirma su parte
- **THEN** se abre un Expediente por solicitud y el envío sale de la bandeja con la última

Prueba: `backend/tests/test_envelopes.py::test_each_area_confirms_its_part`

#### Scenario: Eran la misma

- **GIVEN** dos solicitudes que el código ha separado
- **WHEN** una persona las pone en el mismo Expediente
- **THEN** se abre uno solo con las dos

Prueba: `backend/tests/test_envelopes.py::test_a_person_can_say_they_are_one`

#### Scenario: Fallo a mitad

- **GIVEN** un reparto en dos Expedientes
- **WHEN** falla al abrir el segundo
- **THEN** el primero queda abierto y lo demás sigue en la bandeja, sin repetirse

Prueba: `backend/tests/test_envelopes.py::test_a_failure_half_way_keeps_the_rest`

#### Scenario: Respuesta con otra solicitud

- **GIVEN** una respuesta con la referencia de un Expediente
- **WHEN** trae además una solicitud distinta
- **THEN** no se une sola y decide una persona

Prueba: `backend/tests/test_envelopes.py::test_a_reply_with_another_request_is_not_joined`

#### Scenario: Recorrido en el portal

- **GIVEN** un correo con una solicitud de Life y un parte de siniestro
- **WHEN** Ana y Laura abren «Correos sin asignar»
- **THEN** cada una ve y confirma solo sus documentos

Prueba: `e2e/portal.mjs`

### Requirement: El correo lo lee un agente

El agente de Correo DEBE (SHALL) decir dónde empieza el mensaje anterior que arrastra un correo y cómo llama el bróker a su solicitud. El código DEBE (SHALL) comprobar que las dos
cosas están escritas. Si el agente no responde, el correo se DEBE (SHALL) tratar entero y sin Referencia del bróker.

#### Scenario: Referencia inventada

- **GIVEN** una referencia que no está en el correo o que no lleva ninguna cifra
- **WHEN** la propone el agente
- **THEN** no se usa

Prueba: `backend/tests/test_mails.py::test_a_reference_must_be_written_and_carry_a_figure`

#### Scenario: Su examen

- **GIVEN** la configuración inicial del agente de Correo
- **WHEN** se examina con su Golden Dataset
- **THEN** lo supera, sin cortar nada de lo que ha escrito el bróker

Prueba: `backend/tests/test_support_agents.py::test_the_initial_version_passes_its_dataset`

### Requirement: La respuesta a una Oferta

La respuesta de un bróker a una Oferta DEBE (SHALL) unirse a su Expediente con los mismos controles que cualquier otra. Solo DEBE (SHALL) admitirse la del bróker que hizo la solicitud.

#### Scenario: Contesta otro bróker

- **GIVEN** una Oferta enviada a un bróker
- **WHEN** otro la acepta con la misma referencia
- **THEN** se rechaza y no se emite nada

Prueba: `backend/tests/test_offers.py::test_another_broker_cannot_answer`
