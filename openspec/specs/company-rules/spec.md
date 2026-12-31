# Especificación: Reglas de la Compañía

**Personas:** [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Siniestros sénior](../../../docs/personas.md#senior_claims), [Finanzas sénior](../../../docs/personas.md#senior_finance), [Gobierno IA](../../../docs/personas.md#ai_governance)

## Purpose

Que cada Compañía suscriba, tarifique y pague con sus propias reglas, las cambie sin tocar código y se sepa siempre con cuáles se decidió
cada Expediente.

## Requirements

### Requirement: Las reglas son datos de la Compañía

Las reglas de suscripción, Suplementos, siniestros, pagos y primas DEBEN (SHALL) venir de un Paquete de reglas, separado del código
del producto. Cada instalación es de una Compañía. Los importes y criterios que citan las demás especificaciones son los de la
Compañía A.

#### Scenario: Dos Compañías, dos respuestas

- **GIVEN** la misma solicitud de Property
- **WHEN** entra en la instalación de la Compañía A y en la de la Compañía B
- **THEN** A la emite sola y B la deja en la Cola humana, con otra prima

Prueba: `backend/tests/test_company_rules.py::test_the_same_application_gets_another_answer_in_another_company`

#### Scenario: La Compañía A decide como antes

- **GIVEN** miles de solicitudes al azar
- **WHEN** se comparan su paquete y las reglas que estaban en el código
- **THEN** la decisión, los motivos y la prima son los mismos

Prueba: `backend/tests/test_rulebook.py::test_company_a_underwrites_property_as_before`

#### Scenario: Los siniestros de la Compañía A

- **GIVEN** miles de siniestros al azar
- **WHEN** se comparan su paquete y las reglas que estaban en el código
- **THEN** la decisión, los motivos y el importe son los mismos

Prueba: `backend/tests/test_rulebook.py::test_company_a_decides_claims_as_before`

### Requirement: Controles que ningún paquete quita

El producto DEBE (SHALL) mantener, digan lo que digan las reglas de la Compañía, la revisión de los datos dudosos y de una posible
prompt injection, el paso a SIU con el Semáforo de fraude en rojo, la persona en el ámbar, los 4 ojos en los pagos que no son
automáticos y que Life no se rechace sin una persona.

#### Scenario: Un paquete que lo permite todo

- **GIVEN** un paquete sin criterios y con los límites más altos posibles
- **WHEN** llega un dato dudoso, un fraude en rojo o ámbar o una posible prompt injection
- **THEN** se decide igual que con cualquier otro paquete: nada de eso sigue solo

Prueba: `backend/tests/test_rulebook.py::test_no_package_removes_the_controls_of_the_product`

#### Scenario: Rechazo en Life

- **GIVEN** una regla de Life que dice «rechazar»
- **WHEN** se cumple
- **THEN** el Expediente espera a una persona

Prueba: `backend/tests/test_rulebook.py::test_life_is_never_rejected_without_a_person`

### Requirement: Contenido válido

El sistema DEBE (SHALL) rechazar un paquete que el Motor de reglas no entiende del todo, y decir en qué fichero y en qué punto falla.

#### Scenario: Regla que no se entiende

- **GIVEN** un dato que no existe, un operador que no le corresponde, un tramo que no sube o un valor que no es un número
- **WHEN** se comprueba el paquete
- **THEN** se rechaza y se explica el fallo

Prueba: `backend/tests/test_rulebook.py::test_a_package_the_engine_does_not_understand_is_rejected`

#### Scenario: Borrador mal escrito

- **GIVEN** unas reglas con un error
- **WHEN** se guardan desde el portal
- **THEN** no se guarda nada y se enseña cada error

Prueba: `backend/tests/test_rules_lifecycle.py::test_invalid_rules_are_explained_and_not_saved`

### Requirement: Fórmula de cada Compañía

La prima DEBE (SHALL) salir de los pasos que define la Compañía: tasas, factores por valor o por tramos e importes fijos. Un mismo
riesgo da el mismo resultado con las mismas reglas.

#### Scenario: Otra fórmula

- **GIVEN** un restaurante con los mismos datos en las dos Compañías
- **WHEN** se calcula su prima
- **THEN** cada una da la suya, y B tiene en cuenta el tipo de cocina, que A no pregunta

Prueba: `backend/tests/test_rulebook.py::test_the_same_restaurant_has_another_price_in_company_b`

#### Scenario: Fórmula que no cuadra

- **GIVEN** una fórmula sin base, con un factor a cero o con un tramo repetido
- **WHEN** se comprueba
- **THEN** se rechaza

Prueba: `backend/tests/test_rulebook.py::test_a_price_that_does_not_add_up_is_rejected`

### Requirement: Solo se piden los datos que se usan

Un dato DEBE (SHALL) ser obligatorio solo si lo usa la fórmula o un criterio de esa Compañía. Una Compañía puede añadir Campos propios,
decir en qué riesgos hacen falta y con qué pregunta se piden. Silenciar un dato NO DEBE (SHALL NOT) salir más barato que contestarlo.

#### Scenario: Dato que solo hace falta a veces

- **GIVEN** la Compañía B, que pregunta por la cocina solo a los restaurantes
- **WHEN** llega la solicitud de una oficina
- **THEN** no se pide

Prueba: `backend/tests/test_rulebook.py::test_a_field_that_does_not_apply_is_not_asked_for`

#### Scenario: Falta un Campo propio

- **GIVEN** un restaurante que no dice cómo es su cocina
- **WHEN** se evalúa
- **THEN** se pide al bróker con la pregunta de la Compañía, y con la respuesta se calcula la prima

Prueba: `backend/tests/test_company_rules.py::test_the_broker_is_asked_for_the_fields_of_the_company`

#### Scenario: El silencio no abarata

- **GIVEN** un Campo propio que, si falta, se cobra con recargo
- **WHEN** se comprueba la fórmula
- **THEN** se rechaza si algún valor posible sale más caro que no contestar

Prueba: `backend/tests/test_rulebook.py::test_silence_is_never_cheaper_than_an_answer`

#### Scenario: Lectura de un Campo propio

- **GIVEN** un documento que trae un Campo propio
- **WHEN** se lee
- **THEN** se propone con su página y su cita, como cualquier otro dato

Prueba: `backend/tests/test_rulebook.py::test_own_fields_are_read_from_the_documents`

### Requirement: Versiones que no se editan

Cada Versión de reglas aprobada DEBE (SHALL) quedar como está. Un cambio es una versión nueva, y volver atrás crea otra con el
contenido de la anterior. Solo una rige a la vez.

#### Scenario: Vuelta atrás

- **GIVEN** `v1` y `v2` aprobadas, y `v2` en vigor
- **WHEN** se vuelve a `v1`
- **THEN** nace `v3` en borrador con el contenido de `v1`, y se evalúa y se aprueba como las demás

Prueba: `backend/tests/test_rules_lifecycle.py::test_going_back_is_a_new_version_with_the_old_content`

#### Scenario: Entrada en vigor con fecha

- **GIVEN** una versión aprobada para dentro de unos días
- **WHEN** llega el momento
- **THEN** pasa a regir sola; hasta entonces se puede cancelar

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_scheduled_version_comes_into_force_on_its_own`

### Requirement: Cada Expediente conserva sus reglas

Un Expediente DEBE (SHALL) seguir hasta el final con la Versión de reglas con la que empezó, y la póliza guarda la suya. Solo una
persona con permiso, con un motivo, puede pasar un Expediente abierto a las reglas en vigor: se recalcula y las firmas dadas dejan de
valer.

#### Scenario: Aprobación con un Expediente abierto

- **GIVEN** un Expediente en la Cola humana que empezó con `v1`
- **WHEN** se aprueba `v2` y después se aprueba el Expediente
- **THEN** la póliza se emite con las condiciones de `v1`, y la siguiente solicitud usa `v2`

Prueba: `backend/tests/test_product.py::test_an_open_case_keeps_its_rules_version`

#### Scenario: Cambio pedido por una persona

- **GIVEN** ese mismo Expediente con una firma
- **WHEN** un sénior con Autorización lo pasa a `v2`, con su motivo
- **THEN** se recalcula con `v2`, queda anotado y hay que volver a firmarlo

Prueba: `backend/tests/test_company_rules.py::test_a_senior_moves_an_open_case_to_the_rules_in_force`

### Requirement: Evaluación antes de aprobar

Una versión DEBE (SHALL) evaluarse contra las reglas en vigor: los casos propios de la Compañía, los Golden Datasets de los agentes y los
Casos guardados. La evaluación enseña la prima de cada caso antes y después y qué Expedientes recientes cambiarían. Una sección cambiada
sin casos propios no se aprueba.

#### Scenario: Reglas que aprueban de más

- **GIVEN** un borrador con un límite automático demasiado alto
- **WHEN** se evalúa
- **THEN** no la supera y no se puede aprobar

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_evaluation_blocks_rules_that_approve_too_much`

#### Scenario: Expedientes que cambiarían

- **GIVEN** un borrador y los Expedientes recientes
- **WHEN** se evalúa
- **THEN** dice cuáles tendrían otra decisión u otra prima

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_impact_says_which_cases_would_change`

#### Scenario: Evaluación atrasada

- **GIVEN** una versión evaluada contra unas reglas que ya no rigen
- **WHEN** se intenta aprobar
- **THEN** se rechaza y se pide evaluarla de nuevo

Prueba: `backend/tests/test_rules_lifecycle.py::test_an_evaluation_against_an_old_version_does_not_count`

#### Scenario: Caso guardado después

- **GIVEN** un caso que se guarda tras evaluar
- **WHEN** se intenta aprobar
- **THEN** se pide evaluarla de nuevo

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_case_saved_after_evaluating_blocks_the_approval`

#### Scenario: Sección sin casos

- **GIVEN** unas reglas cambiadas sin ningún caso propio
- **WHEN** se intenta aprobar
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_rules_without_cases_are_not_approved`

### Requirement: Las aprueba quien responde de cada parte

Una versión DEBE (SHALL) aprobarla alguien que no la haya escrito ni editado. Property, Life y Suplementos los aprueba suscripción sénior
con Autorización en ese ramo; siniestros, siniestros sénior; pagos y primas, Finanzas sénior, también con Autorización en esa área. Gobierno IA
puede escribirlas, pero de ellas solo aprueba las Herramientas. Si cambia varias partes, hacen falta todas las aprobaciones. Quien
aprueba consta como Responsable de esas reglas.

#### Scenario: Quien las escribe

- **GIVEN** una versión evaluada
- **WHEN** la aprueba quien la escribió
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_version_needs_its_evaluation_and_another_person`

#### Scenario: Quien no responde de esa parte

- **GIVEN** un cambio de Property
- **WHEN** lo aprueba Gobierno IA, o un sénior sin Autorización en Property
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_only_whoever_answers_for_a_section_approves_it`

#### Scenario: Cambio en varias partes

- **GIVEN** un cambio en Property y en siniestros
- **WHEN** lo aprueba solo una de las dos personas
- **THEN** sigue sin regir hasta que aprueba la otra

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_change_in_several_sections_needs_every_approval`

#### Scenario: Borrador editado

- **GIVEN** un borrador ya evaluado
- **WHEN** otra persona lo edita
- **THEN** pierde la evaluación y las aprobaciones, y quien edita ya no puede aprobarlo

Prueba: `backend/tests/test_rules_lifecycle.py::test_editing_a_draft_voids_what_was_done_and_makes_you_its_author`

### Requirement: Se escriben con formularios

El portal DEBE (SHALL) permitir cambiar las reglas sin escribir ficheros, con los datos y las comparaciones que admite cada parte, y probarlas
con los casos antes de guardar.

#### Scenario: Prueba sin guardar

- **GIVEN** unos cambios a medio escribir
- **WHEN** se prueban los casos
- **THEN** se ve cuáles dejan de coincidir y no se guarda nada

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_draft_can_be_tried_before_saving_it`

#### Scenario: Recorrido en el portal

- **GIVEN** Carlos en «Reglas»
- **WHEN** cambia la Franquicia, prueba, guarda y evalúa, y Marta aprueba
- **THEN** la versión nueva queda en vigor

Prueba: `e2e/portal.mjs`

### Requirement: La Compañía se lleva sus reglas

El sistema DEBE (SHALL) exportar cualquier versión en ficheros YAML y crear un borrador a partir de ellos. NO DEBE (SHALL NOT) mezclar las
reglas de dos Compañías.

#### Scenario: Ida y vuelta

- **GIVEN** una versión exportada
- **WHEN** se importa
- **THEN** da un borrador con el mismo contenido

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_company_can_take_its_rules_and_bring_them_back`

#### Scenario: Ficheros de otra Compañía

- **GIVEN** la instalación de la Compañía A
- **WHEN** se importan los ficheros de B
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_files_of_another_company_are_not_mixed_up`

### Requirement: La IA propone reglas a partir de un manual

La Redacción de reglas DEBE (SHALL) proponer cada regla con la frase del manual de la que sale. Sin esa cita se descarta. NO DEBE (SHALL NOT)
guardar ni cambiar nada: una persona elige, y lo elegido es un borrador que pasa por la evaluación y la aprobación.

#### Scenario: Propuesta con su cita

- **GIVEN** un manual en texto
- **WHEN** se lee
- **THEN** se enseñan las propuestas con su cita y lo que hay ahora, y no se guarda nada

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_ai_proposes_rules_with_their_quote_and_saves_nothing`

#### Scenario: Propuesta sin apoyo

- **GIVEN** una propuesta cuya cita no está en el manual, u otra con una cifra que la cita no dice
- **WHEN** se comprueba
- **THEN** la primera se descarta y la segunda se avisa

Prueba: `backend/tests/test_rules_lifecycle.py::test_a_proposal_without_support_is_discarded_or_flagged`

#### Scenario: Lo elegido

- **GIVEN** unas propuestas elegidas por una persona
- **WHEN** se crea el borrador
- **THEN** se evalúa y se aprueba como cualquier otro

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_chosen_proposals_become_a_draft_like_any_other`

#### Scenario: Kill Switch

- **GIVEN** la Redacción de reglas en pausa
- **WHEN** se pide leer un manual
- **THEN** se rechaza

Prueba: `backend/tests/test_rules_lifecycle.py::test_the_ai_can_be_stopped`

### Requirement: Las reglas con un formato anterior siguen valiendo

El sistema DEBE (SHALL) leer las Versiones de reglas y los ficheros escritos con un formato anterior sin cambiar lo guardado, y DEBE (SHALL) decidir y cobrar con ellos
lo mismo que antes.

#### Scenario: Una versión guardada

- **GIVEN** unas reglas aprobadas cuando Property y Life iban aparte
- **WHEN** se leen
- **THEN** dicen lo mismo que las de ahora, salvo los casos de prueba añadidos

Prueba: `backend/tests/test_old_rules.py::test_the_old_rules_say_the_same_as_the_new_ones`

#### Scenario: Lo aprobado no se toca

- **GIVEN** esa misma versión
- **WHEN** se usa
- **THEN** su contenido y su huella no cambian

Prueba: `backend/tests/test_old_rules.py::test_a_published_version_is_read_without_touching_it`

#### Scenario: Ficheros antiguos

- **GIVEN** una exportación con las carpetas `property/` y `life/`
- **WHEN** se importa
- **THEN** se admite como Ramos

Prueba: `backend/tests/test_old_rules.py::test_old_files_can_still_be_imported`

#### Scenario: Un criterio que ya regía sin caso

- **GIVEN** un criterio en vigor que ningún caso prueba
- **WHEN** se evalúa un borrador que no lo toca, y otro que lo cambia
- **THEN** solo el segundo necesita su caso

Prueba: `backend/tests/test_old_rules.py::test_a_rule_already_in_force_without_a_case_does_not_block_other_changes`

### Requirement: Cada campo dice cómo se lee

Los campos de un Ramo y su importe asegurado DEBEN (SHALL) admitir Indicaciones de lectura: cómo leerlo, con qué otros nombres aparece, con qué no confundirlo y un
ejemplo. Son parte de la Versión de reglas y solo valen en ese Ramo.

#### Scenario: Se escriben con las demás reglas

- **GIVEN** un campo con indicaciones
- **WHEN** se exporta el paquete y se vuelve a importar
- **THEN** dice lo mismo, y unas reglas sin indicaciones conservan la huella que tenían

Prueba: `backend/tests/test_reading_hints.py::test_hints_are_written_in_files_and_only_change_the_fingerprint_when_used`

#### Scenario: Indicaciones que confunden

- **GIVEN** un nombre que ya es de otro campo, o que está a la vez en «también aparece como» y en «no confundir con»
- **WHEN** se comprueba el paquete
- **THEN** se rechaza y se explica el fallo

Prueba: `backend/tests/test_reading_hints.py::test_hints_that_would_mislead_are_rejected`

### Requirement: Las indicaciones pasan por los Golden Datasets

Un borrador que cambia Indicaciones de lectura DEBE (SHALL) evaluarse con los Golden Datasets de lectura y de decisión, con las indicaciones nuevas y con las que
rigen. NO DEBE (SHALL NOT) aprobarse si lee peor en algún formato, si da un valor que no está o si hay algo escrito que la evaluación no ha podido probar.

#### Scenario: Qué se mide

- **GIVEN** un borrador que cambia las indicaciones de un campo de Ciber
- **WHEN** se evalúa
- **THEN** se leen los casos de Ciber con ellas y sin ellas, y consta cuántos traen ese dato y con qué versiones se ha leído

Prueba: `backend/tests/test_reading_hints.py::test_new_hints_go_through_the_golden_datasets`

#### Scenario: Lee peor

- **GIVEN** una indicación que hace perder un dato que antes se leía
- **WHEN** se evalúa
- **THEN** no la supera, y dice en qué formato y en qué campo

Prueba: `backend/tests/test_reading_hints.py::test_hints_that_read_worse_are_not_approved`

#### Scenario: El lector simulado

- **GIVEN** una explicación, un ejemplo o un «no confundir con», y el lector simulado, que no los lee
- **WHEN** se intenta aprobar
- **THEN** se rechaza y se pide evaluar con un modelo real

Prueba: `backend/tests/test_reading_hints.py::test_what_the_simulated_reader_ignores_is_not_taken_as_proven`

#### Scenario: Ningún caso trae el dato

- **GIVEN** indicaciones en un campo que no está en ningún caso
- **WHEN** se evalúa
- **THEN** no la supera y dice qué campo no ha probado nadie

Prueba: `backend/tests/test_reading_hints.py::test_a_field_without_cases_is_not_approved`

#### Scenario: Cambia quien lee

- **GIVEN** un borrador evaluado
- **WHEN** se promociona otra versión de la Ingesta y después se intenta aprobar
- **THEN** se pide evaluarlo de nuevo

Prueba: `backend/tests/test_reading_hints.py::test_another_reader_needs_another_evaluation`

### Requirement: Probar la lectura antes de guardar

Quien escribe reglas DEBE (SHALL) poder leer un PDF con lo que está escribiendo y ver el valor de cada campo, su cita y lo que se leía con las indicaciones en vigor. NO
DEBE (SHALL NOT) guardarse el documento ni las reglas.

#### Scenario: Antes y después

- **GIVEN** una indicación a medio escribir y un PDF
- **WHEN** se prueba la lectura
- **THEN** se ve qué cambia en cada campo y qué parte no tiene en cuenta el lector simulado, y no se guarda nada

Prueba: `backend/tests/test_reading_hints.py::test_a_reading_can_be_tried_before_saving_it`

#### Scenario: En el portal

- **GIVEN** Carlos en el editor de Ciber
- **WHEN** escribe otro nombre para la facturación y prueba un PDF que la llama así
- **THEN** ve el dato que antes no se encontraba

Prueba: `e2e/portal.mjs`

### Requirement: Las palabras de las reglas se entienden

Cuando una regla mira un texto libre, el agente de Encaje DEBE (SHALL) decir cuáles de las palabras de la Compañía lo describen. El Motor de reglas DEBE (SHALL) decidir con esa respuesta y con lo que está escrito, y si
el resultado o la prima cambian NO DEBE (SHALL NOT) decidir solo: lo hace una persona, que ve la diferencia.

#### Scenario: Las dos lecturas coinciden

- **GIVEN** una oficina dentro de apetito, o un «Taller de pirotecnia»
- **WHEN** se evalúa
- **THEN** se aprueba o se rechaza sin intervención, como antes

Prueba: `backend/tests/test_fitting.py::test_when_words_and_meaning_agree_nothing_changes`

#### Scenario: Una exclusión con otras palabras

- **GIVEN** la actividad «Venta de petardos» y la exclusión «pirotecnia»
- **WHEN** se evalúa
- **THEN** espera a una persona con la propuesta de rechazo

Prueba: `backend/tests/test_fitting.py::test_an_exclusion_said_in_other_words_reaches_a_person`

#### Scenario: Una exclusión que se niega

- **GIVEN** la actividad «Oficina de minería, sin explosivos»
- **WHEN** se evalúa
- **THEN** no se rechaza sola: decide una persona, que ve qué palabra aparece

Prueba: `backend/tests/test_fitting.py::test_naming_an_exclusion_to_deny_it_does_not_reject`

#### Scenario: El precio

- **GIVEN** la actividad «Oficina de ventas, sin almacén»
- **WHEN** se calcula la prima
- **THEN** es la de oficina, y la confirma una persona

Prueba: `backend/tests/test_fitting.py::test_the_price_follows_the_meaning_and_a_person_confirms_it`

#### Scenario: Una pregunta que depende de la actividad

- **GIVEN** una Compañía que pregunta por la cocina a los restaurantes
- **WHEN** llega un «Bar de tapas»
- **THEN** también se le pregunta

Prueba: `backend/tests/test_fitting.py::test_a_question_depends_on_the_meaning`

### Requirement: Sin respuesta del Encaje decide una persona

Si el agente de Encaje está en pausa, falla o contesta algo que no está en la lista, el Expediente DEBE (SHALL) esperar a una persona. Un texto igual a una palabra de las reglas NO DEBE (SHALL NOT) preguntarse.

#### Scenario: En pausa

- **GIVEN** el Kill Switch del Encaje activado
- **WHEN** entra una solicitud con un texto que las reglas no nombran
- **THEN** espera a una persona y el motivo dice que la IA no ha respondido

Prueba: `backend/tests/test_fitting.py::test_the_agent_in_pause_sends_the_case_to_a_person`

#### Scenario: Una palabra inventada

- **GIVEN** una respuesta con una palabra que no está en la lista, o repetida
- **WHEN** se lee
- **THEN** cuenta como no contestada

Prueba: `backend/tests/test_fitting.py::test_an_answer_out_of_the_list_is_no_answer`

#### Scenario: Una persona escribe la palabra de las reglas

- **GIVEN** un Expediente parado por la actividad «Bufete de abogados»
- **WHEN** una persona la corrige por «Oficina»
- **THEN** no se vuelve a preguntar y se puede aprobar

Prueba: `backend/tests/test_fitting.py::test_a_person_sees_what_the_agent_understood`

### Requirement: Otras Franquicias y validez de la Oferta

Cada Ramo DEBE (SHALL) poder decir qué otras Franquicias puede elegir el bróker, por cuánto multiplica cada una la prima y cuántos días vale una Oferta. Una Franquicia mayor NO DEBE (SHALL NOT) subir la prima, y ninguna DEBE (SHALL) bajarla de la mínima del Ramo.

#### Scenario: El precio de cada una

- **GIVEN** un Ramo con dos Franquicias más y una prima mínima
- **WHEN** se calcula la Oferta
- **THEN** cada una lleva su prima, sin bajar de la mínima ni subir de la ofrecida

Prueba: `backend/tests/test_offers.py::test_other_deductibles_never_cost_more_nor_less_than_the_minimum`

#### Scenario: Una Franquicia que no tiene sentido

- **GIVEN** unas reglas con una Franquicia menor que la del Ramo, repetida o que sube la prima
- **WHEN** se comprueban
- **THEN** se rechazan y se dice por qué

Prueba: `backend/tests/test_offers.py::test_deductibles_that_make_no_sense_are_rejected`

### Requirement: Criterios de renovación de la Compañía

El Paquete de reglas DEBE (SHALL) admitir una sección opcional `renovaciones/` con el plazo de búsqueda, la variación de prima automática y los criterios para cambiar condiciones, no renovar o pedir una revisión.

#### Scenario: Se guarda y se exporta

- **GIVEN** el paquete de cada Compañía
- **WHEN** se exporta y se vuelve a leer
- **THEN** la sección no cambia

Prueba: `backend/tests/test_rulebook.py::test_a_package_survives_the_round_trip`

#### Scenario: Casos de la Compañía

- **GIVEN** los casos de `renovaciones/casos.yaml`
- **WHEN** se comprueban
- **THEN** cada uno da el resultado escrito

Prueba: `backend/tests/test_rulebook.py::test_each_company_passes_its_own_cases`

#### Scenario: Sin la sección

- **GIVEN** un paquete sin `renovaciones/`
- **WHEN** se buscan vencimientos
- **THEN** no se abre ninguno

Prueba: `backend/tests/test_renewals.py::test_the_company_says_when_to_look`

### Requirement: Duración, formas de pago e impuestos de la Compañía

Cada Ramo DEBE (SHALL) decir cuántos meses puede durar una póliza sin una persona, qué formas de pago ofrece con su recargo y qué impuestos se cobran con la prima. Unas reglas sin estas condiciones siguen valiendo: un año, pago anual y sin impuestos.

#### Scenario: Condiciones sin sentido

- **GIVEN** un mínimo de meses mayor que el máximo, un recargo en el pago anual o un impuesto del 800 %
- **WHEN** se comprueba el Paquete de reglas
- **THEN** se rechaza y se dice por qué

Prueba: `backend/tests/test_contract.py::test_conditions_that_make_no_sense_are_rejected`

#### Scenario: Reglas guardadas antes

- **GIVEN** un Paquete de reglas sin estas condiciones
- **WHEN** se lee y se vuelve a guardar
- **THEN** conserva su huella

Prueba: `backend/tests/test_contract.py::test_a_package_without_the_new_conditions_keeps_its_digest`

### Requirement: Cambios que el bróker puede pedir

Cada Ramo DEBE (SHALL) poder decir cuántos días se mueve la fecha de efecto, si se cambia la forma de pago y qué coberturas se quitan o se añaden, con su efecto en la prima. Unas reglas sin esta lista no admiten ninguno.

#### Scenario: Una lista sin sentido

- **GIVEN** unas reglas que dejan quitar todas las coberturas, o que bajan la prima al añadir una
- **WHEN** se comprueban
- **THEN** se rechazan y se dice por qué

Prueba: `backend/tests/test_offer_changes.py::test_changes_that_make_no_sense_are_rejected`

#### Scenario: Reglas sin la lista

- **GIVEN** un Paquete de reglas guardado antes
- **WHEN** se lee y se vuelve a guardar
- **THEN** conserva su huella y no admite cambios

Prueba: `backend/tests/test_offer_changes.py::test_a_package_without_the_list_keeps_its_digest`

### Requirement: Quién aprueba una Herramienta

Una Herramienta nueva o cambiada DEBE (SHALL) aprobarla Gobierno IA. Si un Ramo la usa, también DEBE (SHALL) aprobarla el sénior de ese Ramo. Antes, la evaluación DEBE (SHALL) comprobar que el servicio contesta lo que
dice su fichero.

#### Scenario: Cambia el servidor de Catastro

- **GIVEN** un borrador que lleva Catastro a otra dirección
- **WHEN** lo aprueba solo el sénior de Property
- **THEN** sigue sin regir hasta que lo aprueba Gobierno IA

Prueba: `backend/tests/test_tools.py::test_a_tool_is_approved_by_governance_and_by_its_line`

#### Scenario: El servicio no contesta

- **GIVEN** un borrador con una Herramienta cuyo servicio no responde
- **WHEN** se evalúa
- **THEN** no la supera y no se puede aprobar

Prueba: `backend/tests/test_tools.py::test_a_tool_that_does_not_answer_cannot_be_approved`

#### Scenario: Añadirla desde el portal

- **GIVEN** el fichero que ha preparado un developer
- **WHEN** se sube en Reglas
- **THEN** se añade al borrador, o se dice qué corregir

Prueba: `backend/tests/test_tools.py::test_the_portal_reads_a_loose_file`
