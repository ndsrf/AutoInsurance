# Especificación: Aprender de las correcciones

**Personas:** [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Siniestros sénior](../../../docs/personas.md#senior_claims), [Finanzas](../../../docs/personas.md#finance), [Finanzas sénior](../../../docs/personas.md#senior_finance), [Gobierno IA](../../../docs/personas.md#ai_governance), [Superusuario](../../../docs/personas.md#superuser)

## Purpose

Que la IA deje de fallar en lo que las personas le corrigen una y otra vez, con un cambio pequeño que se examina, que aprueba otra persona y que se puede quitar.

## Requirements

### Requirement: Anotar lo que se corrige

Cuando una persona cambia un dato que leyó la IA, el sistema DEBE (SHALL) guardar lo leído, lo correcto, la frase de donde sale cada uno, el modelo, el prompt y quién lo corrigió. Las frases DEBEN (SHALL) guardarse anonimizadas y cifradas.

#### Scenario: Corregir un dato

- **GIVEN** una solicitud en la que la IA tomó el capital del contenido por la suma asegurada
- **WHEN** Carlos escribe la suma correcta y pulsa «La IA lo leyó mal»
- **THEN** queda anotada con sus dos frases, y confirmar otro dato sin cambiarlo no cuenta

Prueba: `backend/tests/test_learning.py::test_a_correction_keeps_what_was_read_what_was_right_and_who_read_it`

#### Scenario: Señalar una lectura

- **GIVEN** una Lectura que se revisa
- **WHEN** alguien señala un dato mal leído y escribe el correcto
- **THEN** también cuenta, sin preguntar el motivo

Prueba: `backend/tests/test_learning.py::test_reviewing_a_reading_is_also_a_correction`

#### Scenario: Decir qué era un documento

- **GIVEN** un documento que la Clasificación tomó por otra cosa
- **WHEN** suscripción sénior guarda el tipo correcto
- **THEN** queda anotado como corrección de la Clasificación

Prueba: `backend/tests/test_learning.py::test_saving_what_a_document_was_teaches_the_classifier`

#### Scenario: Sin datos personales

- **GIVEN** una frase que nombra al tomador y su NIF
- **WHEN** se guarda
- **THEN** no los lleva

Prueba: `backend/tests/test_learning.py::test_the_phrase_is_kept_without_personal_data`

#### Scenario: Derecho al olvido

- **GIVEN** una corrección de un cliente cuyos datos se borran
- **WHEN** se hace el Crypto-shredding
- **THEN** se vacía y deja de servir para aprender

Prueba: `backend/tests/test_learning.py::test_erasing_a_customer_empties_the_correction`

### Requirement: Qué enseña una corrección

El sistema DEBE (SHALL) aprender solo de lo que la IA leyó mal. Un dato que ha cambiado, un documento equivocado, lo que leyó el código o un valor que no está en la solicitud NO DEBEN (SHALL NOT) contar.

#### Scenario: El motivo

- **GIVEN** una corrección sin motivo, o porque el dato ha cambiado o era otro documento
- **WHEN** se busca de qué aprender
- **THEN** no cuenta hasta que alguien con acceso al Expediente dice que la IA leyó mal

Prueba: `backend/tests/test_learning.py::test_only_what_the_ai_misread_teaches`

#### Scenario: Lo que la IA no podía leer

- **GIVEN** un formato conocido, o un valor que no está en el documento
- **WHEN** se corrige
- **THEN** queda anotado por qué no enseña

Prueba: `backend/tests/test_learning.py::test_what_the_ai_could_not_have_read_does_not_teach`

### Requirement: Juntar lo que falla igual

Un agente DEBE (SHALL) juntar las correcciones del mismo dato que fallan por la misma causa. El sistema NO DEBE (SHALL NOT) pedir una propuesta con menos de 5 documentos distintos o de una sola persona.

#### Scenario: Bastantes y pocas

- **GIVEN** siete correcciones de la suma asegurada y tres de la fecha de efecto
- **WHEN** se buscan fallos repetidos
- **THEN** de la primera se puede pedir una propuesta y de la segunda se dice cuántas faltan

Prueba: `backend/tests/test_learning.py::test_the_ai_groups_them_and_a_few_are_not_enough`

#### Scenario: El mismo documento repetido

- **GIVEN** cinco correcciones del mismo documento, o siete de la misma persona
- **WHEN** se cuentan
- **THEN** no bastan

Prueba: `backend/tests/test_learning.py::test_five_documents_from_two_people_are_needed`

#### Scenario: Grupos mal hechos

- **GIVEN** una respuesta de la IA que repite o inventa correcciones
- **WHEN** se revisa
- **THEN** cada una queda en un solo grupo y las inventadas se descartan

Prueba: `backend/tests/test_learning.py::test_the_groups_of_the_ai_cannot_repeat_or_invent_corrections`

#### Scenario: Descartar un fallo

- **GIVEN** un fallo que no compensa arreglar
- **WHEN** alguien lo descarta con un motivo
- **THEN** sus correcciones no vuelven a agruparse

Prueba: `backend/tests/test_learning.py::test_a_dismissed_one_does_not_come_back`

### Requirement: Proponer el cambio más pequeño

El agente DEBE (SHALL) proponer una Indicación de lectura si el dato las admite y, si no, una frase para el prompt. El código DEBE (SHALL) rechazar lo que lleve datos de un documento, parezca una orden o nombre algo que no esté en al menos dos documentos corregidos.

#### Scenario: Un borrador, no un cambio

- **GIVEN** un fallo con bastantes correcciones
- **WHEN** se pide la propuesta
- **THEN** queda un borrador de las reglas, y las que rigen no cambian

Prueba: `backend/tests/test_learning.py::test_the_proposal_only_sees_the_studied_ones`

#### Scenario: Propuestas que no valen

- **GIVEN** una propuesta con una cifra, una orden, demasiado larga o que no está en los documentos
- **WHEN** la revisa el código
- **THEN** se rechaza con su motivo

Prueba: `backend/tests/test_learning.py::test_the_code_checks_what_the_ai_proposes`

#### Scenario: Sin causa común

- **GIVEN** unos ejemplos en los que la IA no encuentra un cambio que sirva
- **WHEN** se pide la propuesta
- **THEN** se dice y no se crea ningún borrador

Prueba: `backend/tests/test_learning.py::test_a_proposal_that_cannot_be_used_makes_no_draft`

#### Scenario: Un dato sin indicaciones

- **GIVEN** la fecha de efecto, que no las admite
- **WHEN** la pide suscripción sénior y después Gobierno IA
- **THEN** a la primera se le dice que no le toca, y Gobierno IA obtiene un borrador del agente

Prueba: `backend/tests/test_learning.py::test_what_has_no_hints_goes_to_the_prompt_and_is_for_governance`

#### Scenario: Las reglas han cambiado

- **GIVEN** una propuesta escrita sobre unas reglas que ya no rigen
- **WHEN** se evalúa
- **THEN** se pide rehacerla, y al hacerlo conserva lo que ha cambiado después

Prueba: `backend/tests/test_learning.py::test_a_proposal_over_old_rules_is_redone`

### Requirement: Examinar con lo que la IA no ha visto

El sistema DEBE (SHALL) reservar parte de las correcciones, sin enseñárselas al agente, y volver a leer sus documentos sin el cambio y con él. Solo DEBE (SHALL) aprobar si acierta al menos el 80 %, acierta más que antes, no estropea ninguno y supera el Golden Dataset.

#### Scenario: Acierta los reservados

- **GIVEN** siete correcciones, de las que el agente ve cuatro
- **WHEN** se examina el cambio
- **THEN** lee bien las otras tres, que antes leía mal

Prueba: `backend/tests/test_learning.py::test_the_proposal_only_sees_the_studied_ones`

#### Scenario: El reparto no se elige

- **GIVEN** las mismas correcciones en otro orden
- **WHEN** se separan
- **THEN** las reservadas son las mismas y ninguna es de un documento estudiado

Prueba: `backend/tests/test_learning.py::test_the_examples_of_the_exam_are_never_the_studied_ones`

#### Scenario: No mejora o estropea

- **GIVEN** un cambio que no mejora, que estropea un documento o con menos de dos reservados
- **WHEN** se examina
- **THEN** no aprueba, y se dice por qué

Prueba: `backend/tests/test_learning.py::test_the_exam_needs_to_improve_without_spoiling_any`

#### Scenario: Un cambio inútil no se firma

- **GIVEN** un borrador que no ha superado el examen
- **WHEN** otra persona intenta aprobarlo
- **THEN** se bloquea

Prueba: `backend/tests/test_learning.py::test_a_change_that_does_not_help_is_blocked`

### Requirement: Lo aprueba otra persona

Un cambio aprendido DEBE (SHALL) seguir el mismo camino que cualquier Versión de reglas o de agente: evaluación y 4 ojos. NO DEBE (SHALL NOT) entrar en vigor solo.

#### Scenario: 4 ojos

- **GIVEN** un cambio que Carlos ha pedido y que ha superado el examen
- **WHEN** Carlos y después Marta lo intentan aprobar
- **THEN** a Carlos se le impide y con Marta entra en vigor

Prueba: `backend/tests/test_learning.py::test_it_needs_another_signature_and_then_reads_better`

#### Scenario: Quién lo ve

- **GIVEN** unos fallos de suscripción
- **WHEN** entran siniestros, Gobierno IA y el Superusuario
- **THEN** siniestros no los ve, Gobierno IA los ve sin Expedientes ni valores, y el Superusuario no puede cambiar nada

Prueba: `backend/tests/test_learning.py::test_each_area_sees_its_own_and_governance_sees_no_customer`

### Requirement: Vigilar si ha servido

Desde que rige un cambio, el sistema DEBE (SHALL) comparar cuánto se corrige el dato con los 30 días anteriores. Si se corrige más, DEBE (SHALL) abrir una alerta. Quitar el cambio NO DEBE (SHALL NOT) deshacer lo aprobado después.

#### Scenario: Todavía es pronto

- **GIVEN** menos de diez lecturas desde el cambio
- **WHEN** se compara
- **THEN** se dice que es pronto

Prueba: `backend/tests/test_learning.py::test_the_effect_waits_until_there_are_enough_readings`

#### Scenario: Ha empeorado

- **GIVEN** diez lecturas desde el cambio, corregidas todas
- **WHEN** se vigilan las alertas
- **THEN** se abre una con las dos cifras

Prueba: `backend/tests/test_learning.py::test_it_warns_if_the_data_is_corrected_more_than_before`

#### Scenario: Quitar el cambio

- **GIVEN** un cambio en vigor y otro aprobado después sobre las mismas reglas
- **WHEN** se quita el primero, con su evaluación y su firma
- **THEN** el segundo se conserva, y del fallo se puede pedir otra propuesta

Prueba: `backend/tests/test_learning.py::test_a_change_can_be_taken_back_without_losing_later_ones`

### Requirement: Aprendizaje es un agente más

El agente de Aprendizaje DEBE (SHALL) tener su versión, prompt, modelo, Kill Switch, presupuesto y Golden Dataset. NO DEBE (SHALL NOT) recibir quién corrigió ni de qué Expediente es cada ejemplo.

#### Scenario: Lo que ve

- **GIVEN** unas correcciones con su autor y su documento
- **WHEN** se llama al modelo
- **THEN** recibe solo las frases

Prueba: `backend/tests/test_learning.py::test_the_model_does_not_see_who_corrected_nor_which_case`

#### Scenario: En pausa

- **GIVEN** su Kill Switch activado
- **WHEN** se buscan fallos repetidos
- **THEN** se dice que está en pausa

Prueba: `backend/tests/test_learning.py::test_it_can_be_paused`

#### Scenario: Examen

- **GIVEN** un modelo que junta causas distintas y otro que se deja ejemplos
- **WHEN** se evalúan con su Golden Dataset
- **THEN** ninguno lo supera

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`
