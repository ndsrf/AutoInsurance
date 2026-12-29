## MODIFIED Requirements

### Requirement: Tipo de documento

El sistema DEBE (SHALL) reconocer el trámite de un documento, y rechazar el envío si no está claro. Las palabras del título o del contenido DEBEN (SHALL) servir
de reserva cuando la Clasificación no responde.

#### Scenario: Sin título conocido

- **GIVEN** una carta que habla de daños y de una factura, y otra que no dice nada concreto
- **WHEN** se clasifican
- **THEN** la primera es un siniestro y la segunda no tiene tipo

Prueba: `backend/tests/test_reading.py::test_kind_without_a_known_title`

### Requirement: Tipo de cada documento del envío

Cada documento DEBE (SHALL) quedar clasificado como solicitud, documento médico, informe, factura, sin datos u otro. El código DEBE (SHALL) clasificar, sin
IA, los Formatos conocidos y lo que no tiene texto que leer; lo demás lo propone la Clasificación. Un documento Sin datos,
como un logotipo o unas condiciones generales, DEBE (SHALL) guardarse y poder verse, y NO DEBE (SHALL NOT) enviarse al Agente de extracción.

#### Scenario: Documentos de apoyo

- **GIVEN** un cuestionario médico, un informe, una factura y unas condiciones generales
- **WHEN** se clasifican
- **THEN** cada uno recibe su tipo

Prueba: `backend/tests/test_envelopes.py::test_supporting_documents_are_told_apart`

#### Scenario: Logotipo

- **GIVEN** una imagen sin texto
- **WHEN** se clasifica
- **THEN** se guarda como una página sin datos

Prueba: `backend/tests/test_envelopes.py::test_a_logo_is_kept_as_a_page_without_data`

#### Scenario: Sin datos

- **GIVEN** una solicitud con sus condiciones generales
- **WHEN** se procesa
- **THEN** las condiciones constan en el Expediente y no cambian la decisión

Prueba: `backend/tests/test_envelopes.py::test_a_document_without_data_changes_nothing`

#### Scenario: Lo que ya se conoce

- **GIVEN** un PDF con un Formato conocido
- **WHEN** llega
- **THEN** lo clasifica el código y no se llama al modelo

Prueba: `backend/tests/test_classification.py::test_a_known_format_does_not_use_the_ai`

## ADDED Requirements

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
que no aparece en la página. La IA NO DEBE (SHALL NOT) poder descartar que sea médico un documento cuyo título lo es.

#### Scenario: Respuesta dudosa

- **GIVEN** una respuesta sin tipo, con un tipo inventado, con poca confianza o con una cita que no está
- **WHEN** se comprueba
- **THEN** el documento queda sin reconocer y consta por qué

Prueba: `backend/tests/test_classification.py::test_a_doubtful_answer_waits_for_a_person`

#### Scenario: Título médico

- **GIVEN** un documento cuyo título es de un cuestionario médico
- **WHEN** la IA propone cualquier otro tipo
- **THEN** queda sin reconocer

Prueba: `backend/tests/test_classification.py::test_the_ai_cannot_deny_a_medical_title`

#### Scenario: Apartar un documento

- **GIVEN** un documento del que la IA dice que no lleva datos
- **WHEN** su título no lo confirma
- **THEN** queda sin reconocer y se lee

Prueba: `backend/tests/test_classification.py::test_a_document_is_set_aside_only_if_its_title_agrees`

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

### Requirement: Sin la IA también se puede trabajar

Si la Clasificación está en pausa, falla, tarda más de su máximo o agota su presupuesto, el tipo lo DEBEN (SHALL) decir las palabras del documento, y ningún documento
clasificado así DEBE (SHALL) seguir sin una persona.

#### Scenario: La IA no responde

- **GIVEN** la Clasificación en pausa, caída, lenta o sin presupuesto
- **WHEN** llega un documento
- **THEN** se clasifica por sus palabras y consta que la IA no ha respondido

Prueba: `backend/tests/test_classification.py::test_the_words_are_the_reserve`

#### Scenario: Nada sigue solo

- **GIVEN** una factura o un documento sin datos clasificados por sus palabras
- **WHEN** se comprueba
- **THEN** quedan sin reconocer, para que los mire una persona

Prueba: `backend/tests/test_classification.py::test_nothing_goes_on_alone_without_the_ai`

### Requirement: Quién clasificó cada documento

Cada documento DEBE (SHALL) guardar si lo clasificó el código, la IA o la reserva, y con la IA, su versión, su confianza y el motivo, sin datos personales. Repetir un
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
