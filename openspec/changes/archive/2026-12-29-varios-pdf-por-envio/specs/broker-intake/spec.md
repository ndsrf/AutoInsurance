## MODIFIED Requirements

### Requirement: Cuatro canales

El sistema DEBE (SHALL) aceptar envíos por correo, SFTP, API de documentos y API JSON y abrir un Expediente por cada envío aceptado,
salvo que traiga varias solicitudes distintas.

#### Scenario: Un envío por cada canal

- **GIVEN** la plataforma arrancada
- **WHEN** se lanzan solicitudes por correo, SFTP, API JSON y API de documentos
- **THEN** cada una abre un Expediente que avanza hasta su estado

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

## ADDED Requirements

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
