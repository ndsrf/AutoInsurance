# Especificación: Entrada de solicitudes del bróker

## Purpose

Recibir los envíos de los brókeres por correo, SFTP, API de documentos y API JSON, rechazar los que no superan los controles y abrir un Expediente por cada uno aceptado.

## Requirements

### Requirement: Cuatro canales

El sistema DEBE (SHALL) aceptar envíos por correo, SFTP, API de documentos y API JSON y abrir un Expediente por cada envío aceptado.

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

El sistema DEBE (SHALL) rechazar los adjuntos que no sean un PDF legible o que contengan la firma de prueba del antivirus (EICAR).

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
- **THEN** llega a `PENDING_SIGNATURE` sin ninguna llamada al modelo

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
