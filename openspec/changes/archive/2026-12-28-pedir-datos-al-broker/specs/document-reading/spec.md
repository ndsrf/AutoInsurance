## ADDED Requirements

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
