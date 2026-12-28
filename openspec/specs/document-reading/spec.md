# Especificación: Lectura de documentos

## Purpose

Pasar de un PDF a datos con su cita, saber cuándo no se ha entendido bien y dejar que una persona lo compruebe.

## Requirements

### Requirement: Un formato conocido se lee sin IA

El sistema DEBE (SHALL) leer con código, sin llamar al modelo, los PDF que encajan por completo en un Formato conocido, con
la página y la cita de cada dato.

#### Scenario: Los cinco tipos de documento

- **GIVEN** un PDF estándar de Property, Life, Suplemento, siniestro o prima
- **WHEN** se lee
- **THEN** se obtienen todos sus datos con cita y no se llama al modelo

Prueba: `backend/tests/test_reading.py::test_known_format_is_read_without_ai`

#### Scenario: Cualquier duda

- **GIVEN** un PDF estándar con un dato repetido, un renglón o una etiqueta de más, o un valor ambiguo o no válido
- **WHEN** se compara con el Formato conocido
- **THEN** no se da por conocido, no se devuelve ningún dato y se dice qué no encaja

Prueba: `backend/tests/test_reading.py::test_any_doubt_is_not_the_known_format`

### Requirement: Lo demás se lee con IA y lo confirma una persona

Un PDF que no lleve un Formato conocido DEBE (SHALL) leerse con el Agente de extracción, y su Expediente DEBE (SHALL) pasar a la
Cola humana aunque las reglas lo aprobaran o lo rechazaran.

#### Scenario: Otra maquetación

- **GIVEN** los mismos datos en una tabla, con una etiqueta cambiada o escaneados
- **WHEN** se leen
- **THEN** los lee el Agente de extracción y hay un motivo para que una persona los confirme

Prueba: `backend/tests/test_reading.py::test_other_formats_are_read_with_ai_and_need_a_person`

#### Scenario: Cola humana en todos los workflows

- **GIVEN** un documento que las reglas aprobarían
- **WHEN** se ha leído con IA u OCR
- **THEN** espera a una persona, y al aprobarlo termina igual que uno de Formato conocido

Prueba: `backend/tests/test_workflows.py::test_only_a_known_format_goes_on_without_a_person`

#### Scenario: Tampoco se rechaza solo

- **GIVEN** una solicitud fuera de apetito cuyo formato ha cambiado
- **WHEN** se evalúa
- **THEN** la decide una persona

Prueba: `backend/tests/test_workflows.py::test_a_doubtful_reading_never_rejects_by_itself`

### Requirement: Un formato que cambia se nota

Si un PDF lleva el título de un Formato conocido pero no encaja, el motivo DEBE (SHALL) decir qué falta y qué es nuevo.

#### Scenario: Etiqueta con otro nombre

- **GIVEN** un parte de siniestro que llama «Total reclamado» al importe
- **WHEN** se lee
- **THEN** el motivo nombra la etiqueta que falta y la nueva

Prueba: `backend/tests/test_reading.py::test_a_renamed_label_is_named`

### Requirement: Páginas escaneadas

El sistema DEBE (SHALL) pasar por OCR local las páginas sin texto fiable, y DEBE (SHALL) señalar las que no haya podido leer.

#### Scenario: Capa de texto que no coincide con lo que se ve

- **GIVEN** una página escaneada con un texto oculto distinto
- **WHEN** se lee
- **THEN** cuenta lo que se ve

Prueba: `backend/tests/test_reading.py::test_the_visible_page_wins_over_a_hidden_text_layer`

#### Scenario: Demasiadas páginas

- **GIVEN** un escaneado con más páginas que el límite de OCR
- **WHEN** se lee
- **THEN** el motivo dice qué páginas no se han leído y sus datos quedan vacíos

Prueba: `backend/tests/test_reading.py::test_pages_beyond_the_ocr_limit_are_reported`

#### Scenario: Cita en un escaneado

- **GIVEN** un dato leído con OCR
- **WHEN** se abre su página
- **THEN** la cita aparece resaltada

Prueba: `backend/tests/test_reading.py::test_quotes_are_highlighted_on_scans`

### Requirement: Tipo de documento

El sistema DEBE (SHALL) reconocer el tipo por el título o por el contenido, y rechazar el envío si no está claro.

#### Scenario: Sin título conocido

- **GIVEN** una carta que habla de daños y de una factura, y otra que no dice nada concreto
- **WHEN** se clasifican
- **THEN** la primera es un siniestro y la segunda no tiene tipo

Prueba: `backend/tests/test_reading.py::test_kind_without_a_known_title`

### Requirement: Revisión de lectura

Una persona con acceso al Expediente DEBE (SHALL) poder comparar cada PDF con lo leído y darlo por bueno o señalar los
campos mal leídos, una sola vez. Se guardan los nombres de los campos, no sus valores.

#### Scenario: Corregir desde la revisión

- **GIVEN** un Expediente en la Cola humana
- **WHEN** quien lo atiende señala un campo y escribe su valor
- **THEN** el Expediente se recalcula, sigue pendiente de decisión y el fallo cuenta en el acierto de ese bróker y formato

Prueba: `scripts/run_demo.py`

#### Scenario: Corrección no válida

- **GIVEN** un valor que no es del tipo del campo
- **WHEN** se envía la revisión
- **THEN** se rechaza y no se anota nada

Prueba: `scripts/run_demo.py`

### Requirement: Probar un PDF sin consecuencias

El sistema DEBE (SHALL) enseñar qué entendería de un PDF sin abrir un Expediente ni guardar el documento.

#### Scenario: Formato nuevo de un bróker

- **GIVEN** un PDF escaneado
- **WHEN** se prueba
- **THEN** se ven su tipo, su formato y sus datos, y no hay ningún Expediente nuevo

Prueba: `scripts/run_demo.py`

### Requirement: Qué significa que falte un dato

Cada dato vacío DEBE (SHALL) decir si no aparece, si el documento lo deja sin contestar o si puede estar y no se ha entendido. Los
indicios de que está los DEBE (SHALL) buscar el código en el texto de cada página, aunque el modelo diga que no aparece.

#### Scenario: Sin contestar

- **GIVEN** una solicitud con «Fumador: Pendiente de contestar» o con la casilla vacía
- **WHEN** se lee
- **THEN** el dato queda vacío, consta que está sin contestar y no se toma el renglón siguiente como respuesta

Prueba: `backend/tests/test_requests.py::test_a_blank_answer_is_not_a_value`

#### Scenario: Está, pero no se ha entendido

- **GIVEN** una solicitud sin la casilla de fumador que dice que dejó el tabaco hace diez años
- **WHEN** se lee
- **THEN** el dato no se pide al bróker: una persona ve la frase resaltada y decide

Prueba: `backend/tests/test_requests.py::test_a_trace_in_the_document_is_never_asked_for`

#### Scenario: Página sin leer

- **GIVEN** un escaneado con una página que no se ha podido leer
- **WHEN** falta un dato
- **THEN** no se da por ausente

Prueba: `backend/tests/test_requests.py::test_an_unread_page_may_hold_the_answer`

### Requirement: Casos de datos que faltan en el Golden Dataset

El Golden Dataset DEBE (SHALL) incluir casos con datos ausentes y con datos presentes sin entender, y DEBE (SHALL) bloquear una versión de
agente que pidiera al bróker algo que el documento ya dice.

#### Scenario: Petición innecesaria

- **GIVEN** un caso cuyo dato está en el documento en otras palabras
- **WHEN** la evaluación detecta que se pediría al bróker
- **THEN** la versión queda bloqueada

Prueba: `backend/tests/test_requests.py::test_the_golden_dataset_blocks_a_needless_request`
