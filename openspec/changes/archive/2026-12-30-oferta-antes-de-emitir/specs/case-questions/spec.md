## MODIFIED Requirements

### Requirement: Preguntar a un Expediente

Quien puede abrir un Expediente DEBE (SHALL) poder preguntarle con sus palabras y recibir una respuesta sacada solo de lo que consta en él: lo que ha anotado la plataforma y sus documentos.

#### Scenario: Por qué ha llegado a mí

- **GIVEN** un Expediente de Life que espera a Ana porque el documento no dice si el tomador fuma
- **WHEN** Ana pregunta «¿Por qué ha llegado a mí?»
- **THEN** la respuesta da ese motivo, con la cita de donde sale

Prueba: `backend/tests/test_questions.py::test_an_answer_cites_and_changes_nothing`

#### Scenario: Qué falta

- **GIVEN** un dato imprescindible sin contestar, otro con lectura dudosa y otro con dos valores
- **WHEN** se prepara lo que verá la IA
- **THEN** cada uno consta como lo que es, y no se dice que los datos estén completos

Prueba: `backend/tests/test_questions.py::test_the_facts_say_what_is_missing_doubtful_or_contradictory`

#### Scenario: La Oferta

- **GIVEN** un Expediente con una Oferta que el bróker ha contestado con una condición
- **WHEN** se pregunta por ella
- **THEN** se conocen su prima, su Franquicia, su caducidad y la frase del bróker

Prueba: `backend/tests/test_questions.py::test_the_facts_tell_the_offer_and_what_the_broker_answered`

#### Scenario: Lo que solo está en un documento

- **GIVEN** un documento que habla de una reparación que nadie ha anotado
- **WHEN** se pregunta por ella
- **THEN** la respuesta cita la página

Prueba: `backend/tests/test_questions.py::test_documents_that_cannot_be_read_are_named`

#### Scenario: Un documento que no se ha podido leer

- **GIVEN** un documento que no cabe en el máximo de páginas
- **WHEN** se pregunta
- **THEN** la respuesta lo nombra entre lo que no ha leído

Prueba: `backend/tests/test_questions.py::test_documents_that_cannot_be_read_are_named`
