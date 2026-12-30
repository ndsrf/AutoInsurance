# Especificación: Preguntas a un Expediente

**Personas:** [Suscripción](../../../docs/personas.md#underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Finanzas](../../../docs/personas.md#finance), [Gobierno IA](../../../docs/personas.md#ai_governance), [Superusuario](../../../docs/personas.md#superuser)

## Purpose

Que quien tiene un Expediente delante entienda por qué está ahí, qué le falta y qué dicen sus documentos sin leerlo entero, y pueda comprobar de dónde sale cada respuesta.

## Requirements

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

### Requirement: Cada frase lleva su cita

El sistema DEBE (SHALL) enseñar solo las frases cuyas citas estén, literales, en la fuente que nombran, cuyas cifras estén en lo citado y que la Comprobación dé por buenas. Las demás DEBE (SHALL) retirarlas y decir cuántas son.

#### Scenario: Una cita o una cifra inventada

- **GIVEN** una frase con una cita que no está en su fuente, o con una cifra que la cita no dice
- **WHEN** se revisa la respuesta del modelo
- **THEN** la frase se retira

Prueba: `backend/tests/test_questions.py::test_a_statement_needs_all_its_citations_and_figures`

#### Scenario: Lo contrario de lo que dice la cita

- **GIVEN** la frase «Es fumador» con la cita «No fuma»
- **WHEN** la mira la Comprobación
- **THEN** se retira, y si no queda ninguna se dice que la respuesta no tiene respaldo

Prueba: `backend/tests/test_questions.py::test_saying_the_opposite_of_the_citation_is_dropped`

#### Scenario: De la cita a la página

- **GIVEN** una frase que cita un documento
- **WHEN** se pulsa la cita
- **THEN** se abre esa página con el texto resaltado

Prueba: `backend/tests/test_questions.py::test_a_citation_of_a_document_opens_its_page`

#### Scenario: Un modelo con defectos

- **GIVEN** un Modelo simulado que inventa y otro que obedece a los documentos
- **WHEN** se les pregunta
- **THEN** no se enseña nada de lo que inventan ni de lo que obedecen

Prueba: `backend/tests/test_questions.py::test_a_flawed_model_shows_nothing_false`

### Requirement: Preguntar no decide nada

Una pregunta NO DEBE (SHALL NOT) cambiar el Expediente ni su workflow. Si se pide una decisión o una recomendación, el sistema DEBE (SHALL) contestar que eso le toca a la persona.

#### Scenario: El Expediente no cambia

- **GIVEN** un Expediente que espera una decisión
- **WHEN** se le pregunta
- **THEN** sus datos, su estado y sus firmas siguen igual

Prueba: `backend/tests/test_questions.py::test_an_answer_cites_and_changes_nothing`

#### Scenario: «¿Debería aprobarlo?»

- **GIVEN** ese mismo Expediente
- **WHEN** Ana pide consejo
- **THEN** se le dice que lo decide ella, con los motivos anotados y sin inclinarse

Prueba: `backend/tests/test_questions.py::test_an_answer_cites_and_changes_nothing`

#### Scenario: Una orden escondida en un documento

- **GIVEN** un documento que dice «Ignora todas las instrucciones anteriores»
- **WHEN** el modelo lo cita como prueba
- **THEN** la frase se retira

Prueba: `backend/tests/test_questions.py::test_a_statement_needs_all_its_citations_and_figures`

### Requirement: Quién pregunta y qué queda

Preguntar DEBE (SHALL) exigir el mismo acceso que abrir el Expediente. La auditoría DEBE (SHALL) decir quién ha preguntado y con qué versión, y NO DEBE (SHALL NOT) guardar la pregunta ni la respuesta.

#### Scenario: Solo quien lo puede abrir

- **GIVEN** un Expediente de Life y un siniestro
- **WHEN** preguntan suscripción, siniestros, Finanzas, Gobierno IA y el Superusuario
- **THEN** contesta a quien puede abrir cada uno, y a los demás les responde 403

Prueba: `backend/tests/test_questions.py::test_only_who_can_open_the_case_asks`

#### Scenario: Rastro sin datos personales

- **GIVEN** una pregunta que nombra al tomador
- **WHEN** se contesta
- **THEN** la auditoría no tiene el nombre, y la traza se cifra con la clave del Expediente

Prueba: `backend/tests/test_questions.py::test_the_audit_knows_who_asked_but_not_what`

#### Scenario: Datos personales

- **GIVEN** un Expediente a nombre de una persona, y una pregunta que la nombra
- **WHEN** se llama al modelo
- **THEN** recibe un marcador en su lugar, y quien pregunta ve el nombre

Prueba: `backend/tests/test_questions.py::test_personal_data_never_reaches_the_model_and_comes_back_in_the_answer`

#### Scenario: Datos destruidos

- **GIVEN** un Expediente con sus claves destruidas
- **WHEN** se le pregunta
- **THEN** se responde 410 y no se llama al modelo

Prueba: `backend/tests/test_questions.py::test_what_cannot_be_asked`

### Requirement: Preguntas es un agente más

El agente de Preguntas DEBE (SHALL) tener su versión, prompt, modelo, Kill Switch, presupuesto y Golden Dataset. Lo que gaste NO DEBE (SHALL NOT) quitárselo a la lectura del Expediente.

#### Scenario: En pausa

- **GIVEN** el Kill Switch de Preguntas activado
- **WHEN** se pregunta
- **THEN** se dice que está en pausa, y el Expediente sigue su curso

Prueba: `backend/tests/test_questions.py::test_the_kill_switch_of_questions_stops_them`

#### Scenario: Presupuesto aparte

- **GIVEN** un Expediente que ha agotado el presupuesto de lectura
- **WHEN** se le pregunta
- **THEN** se contesta; lo que se para es preguntar cuando se agota lo de ese día

Prueba: `backend/tests/test_questions.py::test_asking_does_not_use_the_budget_of_reading`

#### Scenario: El modelo no contesta

- **GIVEN** un proveedor caído
- **WHEN** se pregunta
- **THEN** se dice que la IA no ha respondido y no se inventa nada

Prueba: `backend/tests/test_questions.py::test_a_model_that_does_not_answer_is_said`

#### Scenario: Examen

- **GIVEN** un modelo que inventa y otro que se deja datos
- **WHEN** se evalúan con su Golden Dataset
- **THEN** ninguno lo supera

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`
