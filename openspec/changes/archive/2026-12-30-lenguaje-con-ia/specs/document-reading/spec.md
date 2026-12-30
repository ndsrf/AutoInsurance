## ADDED Requirements

### Requirement: Comprobación de lo leído

Un agente distinto del que lee, la Comprobación, DEBE (SHALL) decir de cada valor si su cita lo apoya, lo contradice, no basta o está sin contestar. Solo
DEBE (SHALL) poder quitar confianza. Un texto, un NIF o un IBAN que no está en la cita, y una cifra que la contradice, NO DEBEN (SHALL NOT) darse por buenos diga lo que diga.

#### Scenario: Dicho con otras palabras

- **GIVEN** una cita que dice «900 mil euros», «el 3 de marzo de 2027» o «fuma diez cigarrillos al día»
- **WHEN** la Comprobación apoya el valor
- **THEN** queda verificado, y sin su apoyo no

Prueba: `backend/tests/test_agent.py::test_what_is_said_in_other_words_needs_the_second_opinion`

#### Scenario: Un visto bueno equivocado

- **GIVEN** un valor que no puede salir de su cita
- **WHEN** la Comprobación lo da por bueno
- **THEN** sigue sin verificar

Prueba: `backend/tests/test_agent.py::test_a_second_opinion_cannot_approve_what_the_quote_does_not_say`

#### Scenario: Comprobación descuidada

- **GIVEN** una Comprobación que no contesta sobre un dato
- **WHEN** se lee el documento
- **THEN** ese dato queda sin verificar

Prueba: `backend/tests/test_models.py::test_a_careless_check_leaves_values_without_confirming`

#### Scenario: Dos modelos que inventan

- **GIVEN** una Interpretación que cambia los valores y una Comprobación que los acepta
- **WHEN** se lee una carta
- **THEN** ninguna cifra ni ningún nombre cambiados se dan por verificados

Prueba: `backend/tests/test_models.py::test_two_liars_cannot_make_up_a_figure_or_a_name`


## MODIFIED Requirements

### Requirement: Tipo de documento

El sistema DEBE (SHALL) reconocer el trámite de un documento, y rechazar el envío si no está claro. NO DEBE (SHALL NOT) deducirlo de una lista de palabras: lo dice
el código si es un Formato conocido, y si no la Clasificación.

#### Scenario: Sin título conocido

- **GIVEN** una carta que habla de daños y de una factura, y otra que no dice nada concreto
- **WHEN** se clasifican
- **THEN** la primera es un siniestro y la segunda no tiene tipo

Prueba: `backend/tests/test_reading.py::test_kind_without_a_known_title`

### Requirement: Qué significa que falte un dato

Cada dato vacío DEBE (SHALL) decir si no aparece, si el documento lo deja sin contestar o si puede estar y no se ha entendido. Lo
DEBE (SHALL) buscar la Comprobación en el documento entero, aunque la Ingesta y la Interpretación digan que no aparece.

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

### Requirement: Dos pasos de IA

Lo que se lee con IA DEBE (SHALL) pasar por dos pasos: la Ingesta localiza el fragmento literal de cada dato y la Interpretación dice
qué vale. Antes trabaja Privacidad, y después la Comprobación. Cada paso DEBE (SHALL) usar su propia versión, y la Lectura DEBE (SHALL) decir con cuál se hizo cada uno.

#### Scenario: Un modelo para cada paso

- **GIVEN** una Ingesta y una Interpretación con modelos distintos
- **WHEN** se lee un documento
- **THEN** cada llamada usa el suyo y la Lectura nombra las dos versiones

Prueba: `backend/tests/test_steps.py::test_each_step_uses_its_own_model`

#### Scenario: Lo que ve el segundo paso

- **GIVEN** un documento con más texto del necesario
- **WHEN** se interpreta
- **THEN** la Interpretación recibe solo los fragmentos localizados

Prueba: `backend/tests/test_steps.py::test_the_second_step_only_sees_the_passages`

#### Scenario: Fragmento inventado

- **GIVEN** una Ingesta que devuelve un fragmento que no está en la página
- **WHEN** se comprueba
- **THEN** se descarta y no llega a la Interpretación

Prueba: `backend/tests/test_steps.py::test_an_invented_passage_does_not_reach_the_second_step`

#### Scenario: Mismo resultado

- **GIVEN** los documentos de ejemplo de cada tipo y formato
- **WHEN** se leen en un paso y en dos
- **THEN** los datos y sus citas son los mismos

Prueba: `backend/tests/test_steps.py::test_two_steps_read_the_same_as_one`

### Requirement: Clasificación con IA

El tipo de un documento sin Formato conocido lo DEBE (SHALL) proponer la Clasificación, de una lista cerrada, con su confianza, una cita literal y el motivo. El texto de
un correo sin PDF se clasifica igual. Al modelo solo se le DEBE (SHALL) enviar el principio del documento, con los datos personales ocultos.

#### Scenario: Un título que el código no conoce

- **GIVEN** un cuestionario médico en inglés
- **WHEN** se clasifica
- **THEN** la IA dice que es un documento médico y queda anotada su versión

Prueba: `backend/tests/test_classification.py::test_the_ai_recognises_what_the_words_did_not`

#### Scenario: En la plataforma

- **GIVEN** la plataforma arrancada
- **WHEN** llega una solicitud de Life con un cuestionario médico en inglés
- **THEN** el Expediente lo guarda como documento médico y espera a una persona

Prueba: `scripts/run_demo.py`

#### Scenario: Solo el principio

- **GIVEN** un documento largo con el nombre y el NIF del cliente
- **WHEN** se clasifica
- **THEN** el modelo recibe como mucho 4 páginas, sin el nombre ni el NIF

Prueba: `backend/tests/test_classification.py::test_only_the_beginning_is_sent_without_names`

#### Scenario: Correo sin documentos

- **GIVEN** un correo que solo trae texto
- **WHEN** llega
- **THEN** su texto lo clasifica la IA

Prueba: `backend/tests/test_classification.py::test_a_mail_without_documents_is_also_sorted`

### Requirement: Ante la duda, una persona

Un documento DEBE (SHALL) quedar sin reconocer, con la duda anotada, si la IA no sabe qué es, no llega a la confianza mínima, da un tipo que no está en la lista o una cita
que no aparece en la página. Un documento del que Privacidad dice que habla de la salud de
alguien NO DEBE (SHALL NOT) aceptarse como un tipo que no sea médico o solicitud.

#### Scenario: Respuesta dudosa

- **GIVEN** una respuesta sin tipo, con un tipo inventado, con poca confianza o con una cita que no está
- **WHEN** se comprueba
- **THEN** el documento queda sin reconocer y consta por qué

Prueba: `backend/tests/test_classification.py::test_a_doubtful_answer_waits_for_a_person`

#### Scenario: Título médico

- **GIVEN** un documento con datos de salud, con cualquier título
- **WHEN** la IA propone un tipo que no es médico ni una solicitud
- **THEN** queda sin reconocer

Prueba: `backend/tests/test_classification.py::test_what_carries_health_data_is_not_called_something_else`

#### Scenario: Apartar un documento

- **GIVEN** un documento del que la IA dice que no lleva datos
- **WHEN** la Comprobación no lo confirma
- **THEN** queda sin reconocer y se lee

Prueba: `backend/tests/test_classification.py::test_a_document_is_set_aside_only_if_a_second_call_agrees`

#### Scenario: Instrucciones escondidas

- **GIVEN** un documento que intenta dar órdenes a la IA
- **WHEN** la IA lo propone como factura o sin datos
- **THEN** queda sin reconocer

Prueba: `backend/tests/test_classification.py::test_orders_to_the_ai_do_not_spare_a_person`

#### Scenario: Puede ser médico

- **GIVEN** un documento que la IA cree médico, pero con dudas
- **WHEN** se reparte
- **THEN** solo lo ve quien puede ver los documentos de Life

Prueba: `backend/tests/test_classification.py::test_what_may_be_medical_is_not_shown_to_everyone`

#### Scenario: La segunda opinión se niega

- **GIVEN** un relato de daños que la IA propone como documento sin datos
- **WHEN** la Comprobación lo lee
- **THEN** el documento queda sin reconocer y consta por qué

Prueba: `backend/tests/test_classification.py::test_the_second_call_can_refuse_to_set_a_document_aside`

### Requirement: Sin la IA también se puede trabajar

Si la Clasificación o Privacidad están en pausa, fallan, tardan más de su máximo o agotan su presupuesto, el documento DEBE (SHALL) quedar sin clasificar para que una persona
diga qué es. El código NO DEBE (SHALL NOT) adivinarlo. Hasta entonces DEBE (SHALL) tratarse como si pudiera ser médico.

#### Scenario: La IA no responde

- **GIVEN** la Clasificación en pausa, caída, lenta o sin presupuesto
- **WHEN** llega un documento
- **THEN** queda sin clasificar y consta que la IA no ha respondido

Prueba: `backend/tests/test_classification.py::test_a_person_decides_if_the_ai_does_not_answer`

#### Scenario: Nada sigue solo

- **GIVEN** cualquier documento sin clasificar
- **WHEN** se comprueba
- **THEN** lo mira una persona, y solo quien puede ver datos de salud

Prueba: `backend/tests/test_classification.py::test_nobody_guesses_without_the_ai`

#### Scenario: Sin Privacidad

- **GIVEN** Privacidad en pausa
- **WHEN** llega un documento
- **THEN** no se envía a la Clasificación

Prueba: `backend/tests/test_classification.py::test_if_nobody_can_hide_the_names_nothing_is_sent`

### Requirement: Quién clasificó cada documento

Cada documento DEBE (SHALL) guardar si lo clasificó el código, la IA o nadie, y con la IA, su versión, su confianza y el motivo, sin datos personales. Repetir un
envío con su Clave de idempotencia NO DEBE (SHALL NOT) volver a llamar al modelo.

#### Scenario: Queda en el Expediente

- **GIVEN** una solicitud con Formato conocido y un cuestionario en inglés
- **WHEN** se abre el Expediente
- **THEN** cada documento dice quién lo clasificó y con qué versión

Prueba: `backend/tests/test_classification.py::test_the_case_keeps_who_sorted_each_document`

#### Scenario: El motivo no nombra a nadie

- **GIVEN** un motivo en el que el modelo repite un NIF
- **WHEN** se guarda
- **THEN** el NIF está oculto

Prueba: `backend/tests/test_classification.py::test_the_reason_that_is_kept_names_nobody`

#### Scenario: Envío repetido

- **GIVEN** un envío ya procesado
- **WHEN** se repite con la misma clave
- **THEN** se contesta lo mismo sin otra llamada

Prueba: `backend/tests/test_classification.py::test_repeating_an_envelope_does_not_ask_again`

#### Scenario: Llamadas con su Expediente

- **GIVEN** una clasificación hecha antes de abrir el Expediente
- **WHEN** se abre
- **THEN** la llamada y su traza cifrada pasan a él

Prueba: `backend/tests/test_classification.py::test_the_calls_go_to_the_case_with_their_trace`

### Requirement: La cita apoya un sí o un no

Un dato de sí o no, o de una lista de opciones, leído con IA DEBE (SHALL) quedar sin verificar si la Comprobación no dice que la frase de su cita lo apoya.

#### Scenario: Cita contraria, dudosa o recortada

- **GIVEN** un documento que dice «No fuma», «Fumador: No consta» o «Fumador: Sí / No»
- **WHEN** el modelo contesta «Sí» con esa cita, entera o recortada
- **THEN** el dato queda sin verificar y con confianza 0

Prueba: `backend/tests/test_agent.py::test_the_quote_must_support_a_yes_or_a_no`

#### Scenario: El modelo que inventa

- **GIVEN** una carta que dice «No fuma» y el modelo simulado `inventor`
- **WHEN** se lee
- **THEN** «Fumador: Sí» no se da por verificado

Prueba: `backend/tests/test_models.py::test_the_inventor_cannot_turn_a_no_into_a_yes`
