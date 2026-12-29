## ADDED Requirements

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
