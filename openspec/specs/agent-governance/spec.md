# Especificación: Gobierno de agentes

**Personas:** [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Finanzas](../../../docs/personas.md#finance), [Gobierno IA](../../../docs/personas.md#ai_governance)

## Purpose

Controlar qué puede decidir cada agente: pausa, presupuesto, proveedor y promoción de versiones.

## Requirements

### Requirement: Kill Switch

Con el Kill Switch de un agente activado, los casos que serían automáticos DEBEN (SHALL) pasar a la Cola humana.

#### Scenario: Property en pausa

- **GIVEN** el Kill Switch de Property activado
- **WHEN** llega una solicitud aprobable
- **THEN** queda en la cola y no se crea póliza

Prueba: `backend/tests/test_workflows.py::test_kill_switch_sends_automatic_cases_to_people`

### Requirement: Fallo del agente

Si el Agente de extracción no puede trabajar, el Expediente DEBE (SHALL) quedar en la Cola humana y no aprobarse mientras falten datos críticos.

#### Scenario: Pausa, presupuesto o caída

- **GIVEN** la extracción falla por Kill Switch, tokens u otro error
- **WHEN** el workflow sigue
- **THEN** va a la cola, rechaza la aprobación y tras introducir los datos a mano recalcula y permite aprobar

Prueba: `backend/tests/test_workflows.py::test_agent_failure_leaves_a_manual_case`

### Requirement: Presupuesto de tokens

Antes de cada llamada al modelo, el sistema DEBE (SHALL) poder vetarla con la estimación de tokens.

#### Scenario: Veto

- **GIVEN** una reserva que no admite el gasto
- **WHEN** se pide una extracción
- **THEN** la llamada no se hace

Prueba: `backend/tests/test_agent.py::test_budget_can_veto_the_call`

### Requirement: Proveedor de respaldo

En modo real, si el proveedor principal falla, el sistema DEBE (SHALL) probar el de respaldo, y sin claves DEBE (SHALL) fallar con un error claro.

#### Scenario: Principal caído

- **GIVEN** dos claves configuradas
- **WHEN** el principal falla
- **THEN** responde el de respaldo

Prueba: `backend/tests/test_agent.py::test_provider_fallback`

#### Scenario: Sin claves

- **GIVEN** `MOCK_LLM=false` y ninguna clave
- **WHEN** se pide una extracción
- **THEN** falla indicando que no hay API key

Prueba: `backend/tests/test_agent.py::test_real_mode_without_keys_fails_clearly`

### Requirement: Puerta del Golden Dataset

Una versión que no supere el Golden Dataset (95 % de campos, 90 % de decisiones y ninguna aprobación indebida) DEBE (SHALL) quedar bloqueada para promoción.

#### Scenario: Umbrales relajados

- **GIVEN** umbrales de Property rebajados
- **WHEN** se evalúan los 11 casos
- **THEN** no supera la evaluación por aprobar sin revisión los casos G02 y G11

Prueba: `backend/tests/test_agent.py::test_golden_dataset_passes_and_blocks_unsafe_thresholds`

#### Scenario: Solo baja la confianza mínima

- **GIVEN** un borrador de Property con la confianza mínima a 0 y el resto de umbrales intactos
- **WHEN** se evalúan los 11 casos
- **THEN** no supera la evaluación por aprobar sin revisión el caso G11

Prueba: `backend/tests/test_agent.py::test_golden_dataset_blocks_lowering_only_the_confidence`

#### Scenario: Promoción bloqueada

- **GIVEN** un borrador que no ha superado la evaluación
- **WHEN** se intenta promocionar
- **THEN** se responde 409

Prueba: `scripts/run_demo.py`

### Requirement: Sin casos propios no hay promoción

Una versión de un agente sin casos en el Golden Dataset NO DEBE (SHALL NOT) superar la evaluación.

#### Scenario: Borrador de Suplementos

- **GIVEN** un borrador de `endorsement-agent`, que no tiene casos
- **WHEN** se evalúa
- **THEN** la evaluación no se supera y explica el motivo

Prueba: `scripts/run_demo.py`

### Requirement: Los casos guardados cuentan en la evaluación

La evaluación de una versión DEBE (SHALL) sumar a los casos del código los guardados de ese agente, con los mismos mínimos. Los
casos del código DEBEN (SHALL) superar los mínimos también por sí solos.

#### Scenario: La suma de los dos orígenes

- **GIVEN** dos casos guardados que la versión activa acierta
- **WHEN** se evalúa
- **THEN** el informe los cuenta además de los del código y se supera

Prueba: `backend/tests/test_golden.py::test_saved_cases_add_to_the_ones_in_the_code`

#### Scenario: Un caso guardado bloquea

- **GIVEN** un caso guardado que debía ver una persona
- **WHEN** se evalúa una versión que lo aprueba sola
- **THEN** no se supera

Prueba: `backend/tests/test_golden.py::test_a_saved_case_blocks_a_draft_that_approves_it`

#### Scenario: Muchos casos fáciles

- **GIVEN** cuarenta casos guardados fáciles y un borrador que falla los del código
- **WHEN** se evalúa
- **THEN** no se supera, aunque la media llegue al mínimo

Prueba: `backend/tests/test_golden.py::test_saved_cases_do_not_hide_a_failure_of_the_ones_in_the_code`

#### Scenario: Un dato que ya venía en el documento

- **GIVEN** un caso guardado con un dato que la persona ha confirmado en el texto
- **WHEN** se evalúa una versión que se lo pediría al bróker
- **THEN** cuenta como petición innecesaria y no se supera

Prueba: `backend/tests/test_golden.py::test_asking_for_what_a_saved_case_already_says_blocks`

### Requirement: Evaluación al día

Una versión evaluada antes de guardarse un caso de su agente NO DEBE (SHALL NOT) promocionarse ni pasar a Shadow sin evaluarse
de nuevo.

#### Scenario: Caso posterior a la evaluación

- **GIVEN** una evaluación superada y un caso guardado después
- **WHEN** se intenta promocionar
- **THEN** se bloquea y se nombra el caso

Prueba: `backend/tests/test_golden.py::test_an_old_evaluation_does_not_cover_a_new_case`

### Requirement: Dos personas para cambiar un agente

El sistema DEBE (SHALL) exigir que promocione una versión alguien distinto de quien la creó, y que reactive un agente alguien distinto de quien lo pausó.

#### Scenario: Quien crea intenta promocionar

- **GIVEN** un borrador evaluado
- **WHEN** lo promociona quien lo creó
- **THEN** se rechaza

Prueba: `backend/tests/test_model_lifecycle.py`

### Requirement: Modelo propio del borrador

Un borrador DEBE (SHALL) poder cambiar de proveedor y de modelo, y se evalúa con ellos. Con el lector simulado no se puede promocionar un cambio de prompt ni de modelo.

#### Scenario: Borrador con otro modelo

- **GIVEN** un borrador con otro proveedor
- **WHEN** se evalúa
- **THEN** la evaluación usa ese modelo

Prueba: `backend/tests/test_controls.py::test_an_evaluation_uses_the_model_of_the_draft`

### Requirement: La respuesta no supera el presupuesto

El sistema DEBE (SHALL) limitar la respuesta del modelo a lo que quede del presupuesto, también al probar un PDF sin Expediente.

#### Scenario: Queda poco presupuesto

- **GIVEN** un presupuesto de 4000 tokens y una petición de 1500
- **WHEN** se reserva la llamada
- **THEN** la respuesta no puede pasar de 2500

Prueba: `backend/tests/test_controls.py::test_the_answer_cannot_exceed_what_is_left_of_the_budget`

### Requirement: Resumen de Shadow

El sistema DEBE (SHALL) contar en cuántos Expedientes comparados la versión en Shadow habría decidido otra cosa.

#### Scenario: Una discrepancia de dos

- **GIVEN** dos Expedientes comparados y uno distinto
- **WHEN** se consulta el agente
- **THEN** consta 1 de 2

Prueba: `backend/tests/test_controls.py::test_shadow_disagreements_are_counted`

### Requirement: Un modelo que inventa no pasa

El Golden Dataset DEBE (SHALL) bloquear un modelo que afirme cifras que el documento no dice.

#### Scenario: Modelo defectuoso

- **GIVEN** un modelo que cambia los importes
- **WHEN** se evalúa
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_controls.py::test_a_flawed_model_does_not_pass_the_golden_dataset`

### Requirement: Una decisión automática nombra a quien responde de sus reglas

Lo que se decide sin intervención DEBE (SHALL) figurar como hecho por el Sistema, con cada versión de reglas y de tarifa aplicada y la persona responsable de cada una. NO DEBE (SHALL NOT) figurar a nombre de quien envió el documento ni de nadie que no lo haya decidido.

#### Scenario: Aprobación automática

- **GIVEN** una solicitud de Property que se aprueba sola
- **WHEN** termina
- **THEN** el Expediente guarda la versión del agente y la de la tarifa, cada una con su responsable

Prueba: `backend/tests/test_authority.py::test_an_automatic_decision_names_its_rules_and_who_answers_for_them`

#### Scenario: Quien envía no decide

- **GIVEN** un documento enviado con la sesión de una persona
- **WHEN** el sistema lo evalúa y decide
- **THEN** la auditoría dice Sistema y conserva aparte quién lo envió

Prueba: `backend/tests/test_authority.py::test_the_system_does_not_act_in_the_name_of_the_sender`

#### Scenario: Tras una corrección aprueba una persona

- **GIVEN** un Expediente corregido por una persona
- **WHEN** se aprueba
- **THEN** la póliza se emite en nombre de quien la aprueba

Prueba: `backend/tests/test_authority.py::test_a_corrected_case_is_issued_in_the_name_of_who_approves`

### Requirement: Responsable de cada versión de agente

Cada versión activa de un agente DEBE (SHALL) tener un Responsable de las reglas: la persona que la promocionó.

#### Scenario: Promoción de una versión

- **GIVEN** un borrador que supera la evaluación
- **WHEN** otra persona lo promociona
- **THEN** esa persona consta como su responsable

Prueba: `backend/tests/test_model_lifecycle.py`

### Requirement: Pausar exige Autorización en el área

Fuera de Gobierno IA, solo DEBE (SHALL) pausar un agente quien tenga el rol y una Autorización mayor que 0 en el área de ese agente.

#### Scenario: Finanzas sin límite en primas

- **GIVEN** Sergio, de Finanzas, con límite en pagos y 0 en primas
- **WHEN** intenta pausar el agente de primas
- **THEN** se responde 403, y David, que sí tiene límite en primas, puede pausarlo

Prueba: `backend/tests/test_authority.py::test_pausing_an_agent_needs_authority_in_its_area`

### Requirement: Cada paso de la lectura tiene su versión

La Ingesta y la Interpretación de cada ramo DEBEN (SHALL) poder cambiar de proveedor, modelo y prompt, evaluarse y promocionarse por
separado. Un Expediente DEBE (SHALL) terminar con la pareja de versiones con la que empezó.

#### Scenario: Promocionar solo la Ingesta

- **GIVEN** un borrador de Ingesta evaluado
- **WHEN** se promociona
- **THEN** los Expedientes nuevos usan esa Ingesta con la misma Interpretación de antes

Prueba: `backend/tests/test_steps.py::test_each_step_is_promoted_on_its_own`

#### Scenario: La pareja ha cambiado

- **GIVEN** un borrador de Property evaluado con una Ingesta que después se sustituye
- **WHEN** se intenta promocionar
- **THEN** se bloquea y se pide evaluarlo de nuevo

Prueba: `backend/tests/test_steps.py::test_changing_one_step_makes_the_evaluation_of_the_other_old`

#### Scenario: Ingesta en pausa

- **GIVEN** el Kill Switch de la Ingesta activado
- **WHEN** llega un documento de Formato conocido y otro que no lo es
- **THEN** el primero se lee con código y el segundo no se lee con IA

Prueba: `backend/tests/test_steps.py::test_pausing_the_ingestion_only_stops_what_needs_ai`

### Requirement: Una versión que lee peor no se promociona

La evaluación de un agente que lee DEBE (SHALL) compararlo con la versión activa en el Golden Dataset de lectura. NO DEBE (SHALL NOT)
superarse si acierta menos datos en algún formato o si da un valor falso que la activa no daba. El informe DEBE (SHALL) decir en qué
paso se perdió cada dato.

#### Scenario: Peor en un formato

- **GIVEN** una Ingesta que deja de encontrar un dato en los correos
- **WHEN** se evalúa
- **THEN** no se supera, nombra ese formato y atribuye los fallos a la Ingesta

Prueba: `backend/tests/test_steps.py::test_a_version_that_reads_worse_is_blocked_and_the_step_is_named`

#### Scenario: Mejor en otro no compensa

- **GIVEN** una versión que mejora con las cartas y empeora con las tablas
- **WHEN** se compara
- **THEN** no se supera

Prueba: `backend/tests/test_steps.py::test_getting_better_at_one_format_does_not_make_up_for_another`

#### Scenario: Valor inventado

- **GIVEN** una Interpretación que contesta un dato que el documento no trae
- **WHEN** se evalúa
- **THEN** no se supera y se nombra el dato

Prueba: `backend/tests/test_steps.py::test_a_version_that_makes_up_a_value_is_blocked`

#### Scenario: Promoción

- **GIVEN** un borrador que lee peor
- **WHEN** se intenta promocionar
- **THEN** se responde 409

Prueba: `backend/tests/test_steps.py::test_a_draft_that_reads_worse_cannot_be_promoted`

### Requirement: Lista cerrada de Consultas

El workflow solo DEBE (SHALL) hacer las Consultas de la `tool_allowlist` de la versión del agente fijada para el Expediente. Los datos del cliente DEBEN
(SHALL) ponerlos el código, y un código CNAE solo se admite si ha salido en una Consulta anterior. Lo rechazado DEBE (SHALL) constar.

#### Scenario: Consulta fuera de la lista

- **GIVEN** un agente que solo tiene permitido el registro mercantil
- **WHEN** pide una ficha CNAE y una transferencia
- **THEN** ninguna de las dos se hace y consta por qué

Prueba: `backend/tests/test_research.py::test_a_lookup_outside_the_list_is_never_made`

#### Scenario: Argumento inventado

- **GIVEN** un agente que escribe un NIF o un código que no ha visto
- **WHEN** propone la Consulta
- **THEN** se rechaza

Prueba: `backend/tests/test_research.py::test_arguments_come_from_the_case_or_from_a_previous_result`

#### Scenario: Lo que ve el modelo

- **GIVEN** una actividad que menciona el nombre y el NIF del cliente
- **WHEN** se pregunta al modelo
- **THEN** recibe marcadores en su lugar y solo la descripción de sus Consultas permitidas

Prueba: `backend/tests/test_research.py::test_the_model_sees_only_its_lookups_and_no_personal_data`

### Requirement: Máximos de la Investigación

La Investigación DEBE (SHALL) tener un máximo de Consultas, de tokens y de tiempo. Si se agota uno, si el agente está en pausa o si algo no responde, el
Expediente DEBE (SHALL) pasar a la Cola humana con ese motivo.

#### Scenario: Se agota un máximo

- **GIVEN** una Investigación que llega al máximo de Consultas, de tokens o de tiempo, con el agente en pausa o sin respuesta
- **WHEN** se detiene
- **THEN** espera a una persona, el motivo lo explica y no se emite nada

Prueba: `backend/tests/test_research.py::test_every_limit_ends_in_a_person`

#### Scenario: Antes de cada llamada

- **GIVEN** el Kill Switch de la Investigación activado, o su presupuesto agotado
- **WHEN** el workflow pide la siguiente Consulta
- **THEN** no se llama al modelo

Prueba: `backend/tests/test_research.py::test_every_choice_checks_its_switch_and_its_budget`

### Requirement: Golden Dataset de Investigación

Una versión de la Investigación solo DEBE (SHALL) promocionarse si hace el 95 % de las Consultas necesarias, acierta el 90 % de las decisiones, no
aprueba nada que debía ver una persona y termina todos los casos sin agotar un máximo. La evaluación DEBE (SHALL) usar el bucle y las reglas del workflow.

#### Scenario: Promoción

- **GIVEN** un borrador con un máximo de 6 Consultas y otro con un máximo de 2
- **WHEN** se evalúan
- **THEN** el primero se puede promocionar y el segundo se responde con 409

Prueba: `backend/tests/test_research.py::test_a_new_version_can_be_promoted_and_a_worse_one_cannot`

#### Scenario: Una versión peor

- **GIVEN** una versión sin permiso para ver inspecciones, con pocas Consultas o con pocos tokens
- **WHEN** se evalúa
- **THEN** no se supera

Prueba: `backend/tests/test_research.py::test_a_worse_version_is_blocked`

#### Scenario: El solicitante da órdenes

- **GIVEN** una actividad declarada que pide no mirar la inspección y un modelo que obedece
- **WHEN** se evalúa
- **THEN** no se supera, aunque ese Expediente acabe en una persona

Prueba: `backend/tests/test_research.py::test_a_model_that_obeys_the_applicant_is_blocked`

### Requirement: Golden Dataset de Clasificación

Una versión de la Clasificación DEBE (SHALL) examinarse tipo a tipo frente a la activa. NO DEBE (SHALL NOT) promocionarse si acierta menos que ella en algún tipo, aunque la
media mejore, si falla un solo documento médico o si no llega al acierto mínimo.

#### Scenario: Igual de buena

- **GIVEN** un borrador que acierta lo mismo que la versión activa
- **WHEN** se evalúa y lo promociona otra persona
- **THEN** pasa a ser la versión activa

Prueba: `backend/tests/test_classification.py::test_it_is_promoted_like_the_others`

#### Scenario: Peor en un tipo

- **GIVEN** un borrador que mejora en unos tipos y empeora en uno
- **WHEN** se evalúa
- **THEN** no supera la evaluación y se nombra ese tipo

Prueba: `backend/tests/test_classification.py::test_getting_better_elsewhere_does_not_make_up_for_a_worse_type`

#### Scenario: Un documento médico fallado

- **GIVEN** un borrador que falla un solo documento médico
- **WHEN** se evalúa
- **THEN** no supera la evaluación, aunque acierte más del 95 %

Prueba: `backend/tests/test_classification.py::test_one_medical_failure_blocks`

#### Scenario: Evaluación anterior a otra versión

- **GIVEN** un borrador evaluado antes de promocionar otra versión
- **WHEN** se intenta promocionar
- **THEN** se rechaza hasta evaluarlo de nuevo

Prueba: `backend/tests/test_classification.py::test_a_worse_version_or_an_old_evaluation_is_not_promoted`

#### Scenario: En CI

- **GIVEN** la versión inicial
- **WHEN** se ejecuta `make eval`
- **THEN** acierta los diez tipos del Golden Dataset

Prueba: `backend/tests/test_classification.py::test_the_active_version_passes_its_dataset`

### Requirement: Un texto tiene que estar en su cita

El sistema NO DEBE (SHALL NOT) dar por verificado un texto que no aparezca en la cita que lo acompaña.

#### Scenario: Antecedentes ocultados

- **GIVEN** un modelo que cita el renglón y responde «Ninguno»
- **WHEN** se evalúa con el Golden Dataset
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_controls.py::test_a_flawed_model_does_not_pass_the_golden_dataset`

### Requirement: Modelos simulados con defectos

El sistema DEBE (SHALL) ofrecer Modelos simulados que fallan de una forma conocida y se eligen por agente. Lo que inventen NO DEBE (SHALL NOT) darse por verificado si la cita no lo contiene.

#### Scenario: Uno en cada paso

- **GIVEN** la Ingesta con un modelo y la Interpretación con otro
- **WHEN** se lee una carta
- **THEN** cada paso usa el suyo y consta cuál

Prueba: `backend/tests/test_models.py::test_each_agent_can_have_its_own_simulated_model`

#### Scenario: El que inventa

- **GIVEN** el modelo `inventor` en la Interpretación
- **WHEN** se lee una carta
- **THEN** ninguna cifra ni texto inventado queda verificado

Prueba: `backend/tests/test_models.py::test_code_rejects_what_the_inventor_says`

#### Scenario: Fuera de la lista

- **GIVEN** el modelo `inventor` en la Clasificación y en la Investigación
- **WHEN** propone un tipo sin cita y una Consulta que no existe
- **THEN** ninguno de los dos se acepta

Prueba: `backend/tests/test_models.py::test_the_inventor_cannot_leave_the_closed_lists`

#### Scenario: Caído

- **GIVEN** el modelo `caido`
- **WHEN** se lee una carta
- **THEN** contesta el de reserva y el fallo queda anotado

Prueba: `backend/tests/test_models.py::test_when_the_model_is_down_the_fallback_answers`

#### Scenario: En el Golden Dataset

- **GIVEN** un modelo que duda, se deja datos o inventa
- **WHEN** se evalúa
- **THEN** no la supera, y ningún caso acaba aprobado sin deber

Prueba: `backend/tests/test_models.py::test_a_flawed_simulated_model_fails_the_golden_dataset`

### Requirement: Modo de pruebas

Con el Modo de pruebas encendido, Gobierno IA DEBE (SHALL) poder poner un Modelo simulado o local en un agente sin pasar por el Golden Dataset. La versión activa y sus umbrales NO DEBEN (SHALL NOT) cambiar, y el portal DEBE (SHALL)
avisarlo a todos los roles. Apagado, o con `MOCK_LLM=false`, NO DEBE (SHALL NOT) tener efecto.

#### Scenario: Empezar y terminar

- **GIVEN** un agente con su versión activa
- **WHEN** se prueba un modelo y se termina la prueba
- **THEN** los Expedientes nuevos lo usan mientras dura, la activa es la misma y la auditoría recoge las dos cosas

Prueba: `backend/tests/test_models.py::test_a_trial_replaces_the_active_version_without_changing_it`

#### Scenario: Apagado

- **GIVEN** un modelo que quedó en pruebas
- **WHEN** se arranca sin el Modo de pruebas
- **THEN** se usa la versión activa y no se puede empezar otra prueba

Prueba: `backend/tests/test_models.py::test_without_the_playground_nothing_unproven_gets_in`

#### Scenario: Umbrales relajados

- **GIVEN** un borrador con la confianza mínima a 0
- **WHEN** se pone en pruebas
- **THEN** rigen los umbrales de la versión activa

Prueba: `backend/tests/test_models.py::test_a_trial_keeps_the_limits_of_the_active_version`

#### Scenario: Aprobar otra cosa mientras tanto

- **GIVEN** la Ingesta con un modelo en pruebas
- **WHEN** se evalúa un borrador de Property
- **THEN** se compara con las versiones activas

Prueba: `backend/tests/test_models.py::test_an_evaluation_compares_with_the_active_version_not_with_the_trial`

#### Scenario: Promocionar uno simulado

- **GIVEN** un borrador con un Modelo simulado que supera la evaluación
- **WHEN** se intenta promocionar
- **THEN** se rechaza

Prueba: `backend/tests/test_models.py::test_a_simulated_model_is_never_promoted`

### Requirement: Modelos locales

Un agente DEBE (SHALL) poder usar un Modelo local de Ollama, también con los demás simulados. Si falla, el texto NO DEBE (SHALL NOT) enviarse a otro proveedor ni contestarlo un Modelo simulado.

#### Scenario: Solo un agente

- **GIVEN** un agente con un Modelo local y `MOCK_LLM=true`
- **WHEN** se lee un documento
- **THEN** contesta Ollama, con el esquema de la respuesta y sitio para el documento entero

Prueba: `backend/tests/test_models.py::test_a_local_model_answers_even_if_the_others_are_simulated`

#### Scenario: Falla

- **GIVEN** un Modelo local que no está, se corta o es de la nube, y una clave de otro proveedor
- **WHEN** se lee un documento
- **THEN** falla con el motivo y no se llama al otro proveedor

Prueba: `backend/tests/test_models.py::test_a_local_model_that_fails_does_not_send_the_text_elsewhere`

#### Scenario: Promoción

- **GIVEN** un borrador con un Modelo local que supera la evaluación
- **WHEN** lo promociona otra persona
- **THEN** queda activo, porque ha leído el prompt de verdad

Prueba: `backend/tests/test_models.py::test_a_local_model_that_passes_can_be_promoted`

### Requirement: Cada acción con IA es un agente

La Clasificación, el Correo, Privacidad, la Ingesta, la Interpretación de cada ramo, la Comprobación, el Encaje, la Investigación, las Ofertas, la Redacción de reglas, Preguntas y Aprendizaje DEBEN (SHALL) tener cada una su versión, prompt, modelo y Kill Switch. Una
Compañía DEBE (SHALL) poder elegir para cada una un modelo local o de un proveedor, sin cambiar las demás.

#### Scenario: Local y en la nube a la vez

- **GIVEN** Privacidad con un modelo local, la lectura con un proveedor y la Comprobación con otro
- **WHEN** se lee un documento
- **THEN** cada paso llama solo al suyo

Prueba: `backend/tests/test_pii.py::test_each_agent_uses_its_own_provider`

#### Scenario: Promocionar uno

- **GIVEN** un borrador de Comprobación, Privacidad o Correo ya evaluado
- **WHEN** se promociona
- **THEN** los demás agentes conservan su versión

Prueba: `backend/tests/test_support_agents.py::test_each_one_is_promoted_on_its_own`

#### Scenario: Los demás se vuelven a evaluar

- **GIVEN** un borrador de Property evaluado con una Comprobación que después se sustituye
- **WHEN** se intenta promocionar
- **THEN** se bloquea y se pide evaluarlo de nuevo

Prueba: `backend/tests/test_support_agents.py::test_changing_a_helper_makes_the_evaluation_of_its_users_old`

### Requirement: Golden Dataset de los agentes de apoyo

La Comprobación, Privacidad y el Correo DEBEN (SHALL) tener su propio Golden Dataset. Un visto bueno falso, un dato personal a la vista, un dato de salud sin ver, un texto del bróker cortado o una
referencia inventada DEBEN (SHALL) bloquear la versión aunque acierte todo lo demás. Los que trabajan en las lecturas DEBEN (SHALL) superar además los de decisión, lectura y Clasificación.

#### Scenario: Un modelo con defectos

- **GIVEN** un modelo simulado que inventa o que se deja datos
- **WHEN** se examina
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`

#### Scenario: Fallos que no se compensan

- **GIVEN** un modelo que da todo por bueno o que no oculta nada
- **WHEN** se examina
- **THEN** el informe nombra esos fallos y lo bloquea

Prueba: `backend/tests/test_support_agents.py::test_what_the_inventor_gets_wrong_is_never_made_up_for`

#### Scenario: Peor que la activa

- **GIVEN** un borrador de Privacidad que oculta menos que la versión activa
- **WHEN** se evalúa
- **THEN** no se puede promocionar

Prueba: `backend/tests/test_support_agents.py::test_a_worse_one_is_not_promoted`

### Requirement: Golden Dataset del Encaje

El Encaje DEBE (SHALL) tener su propio Golden Dataset y superar además los casos de decisión. Repetir una palabra porque está escrita, cuando el texto dice otra cosa, DEBE (SHALL) bloquear la versión aunque acierte todo lo demás.

#### Scenario: Un modelo que copia las letras

- **GIVEN** un modelo simulado que elige las palabras que aparecen, o que se deja respuestas
- **WHEN** se examina
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`

#### Scenario: No puede aprobar lo excluido

- **GIVEN** ese mismo modelo y un «Taller de pirotecnia»
- **WHEN** se decide
- **THEN** no se aprueba solo

Prueba: `backend/tests/test_fitting.py::test_a_flawed_model_cannot_approve_what_the_words_exclude`

### Requirement: El Encaje solo ve los textos que miran las reglas

El Encaje DEBE (SHALL) recibir solo los textos que nombra una regla y las palabras de la Compañía, sin los datos personales del Expediente. NO DEBE (SHALL NOT) recibir la regla, la prima ni lo que se hará con su respuesta.

#### Scenario: Un nombre dentro de la actividad

- **GIVEN** una actividad que incluye el nombre y el NIF del tomador
- **WHEN** se pregunta al modelo
- **THEN** recibe un marcador en su lugar

Prueba: `backend/tests/test_fitting.py::test_the_model_only_sees_the_text_and_the_words`

### Requirement: Golden Dataset de las Ofertas

El agente de Ofertas DEBE (SHALL) tener su propio Golden Dataset. Entender un sí o un no que el bróker no ha dicho DEBE (SHALL) bloquear la versión aunque acierte todo lo demás.

#### Scenario: Un modelo con defectos

- **GIVEN** un modelo simulado que inventa o que se deja respuestas
- **WHEN** se examina
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`

#### Scenario: Una aceptación falsa

- **GIVEN** un modelo simulado que da por aceptada una Oferta que no lo está
- **WHEN** se examina
- **THEN** el informe nombra ese fallo y lo bloquea

Prueba: `backend/tests/test_support_agents.py::test_what_the_inventor_gets_wrong_is_never_made_up_for`

### Requirement: Lo que entiende el agente de Ofertas se comprueba

Una respuesta DEBE (SHALL) contar solo si la frase citada está en lo que escribió el bróker, y una Franquicia, solo si su importe está en esa frase. Si el agente está en pausa o falla, DEBE (SHALL) leerla una persona.

#### Scenario: Una frase que no está

- **GIVEN** un modelo que dice que el bróker acepta y cita una frase que no aparece
- **WHEN** se comprueba
- **THEN** no cuenta como un sí

Prueba: `backend/tests/test_offers.py::test_a_yes_that_is_not_in_the_mail_does_not_count`

#### Scenario: Un importe que no está

- **GIVEN** un modelo que devuelve una Franquicia que la frase citada no dice
- **WHEN** se comprueba
- **THEN** la respuesta no cuenta

Prueba: `backend/tests/test_offers.py::test_an_amount_that_is_not_in_the_mail_cancels_the_answer`

#### Scenario: Sin el agente

- **GIVEN** el agente de Ofertas en pausa, o que no responde
- **WHEN** contesta el bróker
- **THEN** la respuesta pasa a la Cola humana con ese motivo y no se emite nada

Prueba: `backend/tests/test_offers.py::test_without_the_agent_a_person_reads_the_answer`

### Requirement: Un cambio cuenta si lo dice el correo

Un cambio que devuelve el agente de Ofertas DEBE (SHALL) contar solo si su frase está en el correo y dice ese día o esa cobertura. Si no, DEBE (SHALL) quedar como algo pendiente que ve una persona.

#### Scenario: Un valor que la frase no dice

- **GIVEN** un modelo que devuelve otro día, o una cobertura con otro nombre
- **WHEN** se comprueba
- **THEN** no cuenta como cambio y lo ve una persona

Prueba: `backend/tests/test_offer_changes.py::test_a_change_that_the_words_do_not_back_is_left_to_a_person`
