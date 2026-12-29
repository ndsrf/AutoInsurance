# Especificación: QA Sampling

**Personas:** [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Gobierno IA](../../../docs/personas.md#ai_governance)

## Purpose

Revisar a posteriori una parte de las decisiones automáticas de suscripción y Suplementos.

## Requirements

### Requirement: Muestreo de decisiones automáticas

El sistema DEBE (SHALL) marcar cada decisión automática para revisión con la probabilidad configurada, 10 % por defecto.

#### Scenario: Muestreo al 100 %

- **GIVEN** la tasa configurada en 1
- **WHEN** se aprueba sola una solicitud de Life
- **THEN** el Expediente queda marcado

Prueba: `backend/tests/test_workflows.py::test_qa_sampling_marks_automatic_decisions`

#### Scenario: Muestreo desactivado

- **GIVEN** la tasa configurada en 0
- **WHEN** se aprueba sola una solicitud de Property
- **THEN** el Expediente no queda marcado

Prueba: `backend/tests/test_workflows.py::test_property_auto_approval_goes_to_pas_pending_signature`

### Requirement: Muestra forzada

Un envío con `force_qa` DEBE (SHALL) quedar en la muestra si su decisión es automática.

#### Scenario: Desde el simulador

- **GIVEN** un envío por correo con `force_qa`
- **WHEN** se aprueba solo
- **THEN** aparece marcado para QA Sampling

Prueba: `scripts/run_demo.py`

### Requirement: Discrepancias como candidatas

Una revisión en desacuerdo DEBE (SHALL) crear una candidata al Golden Dataset.

#### Scenario: Desacuerdo de un sénior

- **GIVEN** un Expediente de la muestra
- **WHEN** Carlos registra una discrepancia con categoría, decisión correcta y comentario
- **THEN** figura entre las candidatas

Prueba: `scripts/run_demo.py`

### Requirement: Guardar un caso raro

Suscripción sénior DEBE (SHALL) poder guardar un Expediente de Property o Life con PDF como caso del Golden Dataset, esté o no
en la muestra. La persona DEBE (SHALL) indicar la decisión esperada y confirmar los datos correctos.

#### Scenario: Se guarda lo que se ha revisado

- **GIVEN** la vista previa del texto anonimizado
- **WHEN** la persona guarda ese mismo texto
- **THEN** el caso queda en el Golden Dataset; si el texto ya no es el que vio, se responde 409

Prueba: `backend/tests/test_golden.py::test_only_what_the_person_reviewed_is_saved`

#### Scenario: Un dato que el documento no lleva

- **GIVEN** un valor esperado que no aparece en el texto anonimizado
- **WHEN** se pide la vista previa
- **THEN** se rechaza y se nombra el dato, porque ningún agente podría acertarlo

Prueba: `backend/tests/test_golden.py::test_a_wrong_expected_value_is_not_accepted`

### Requirement: Solo suscripción sénior guarda y retira casos

Guardar y retirar un caso DEBE (SHALL) exigir el rol de suscripción sénior y Autorización en el ramo. Retirarlo borra el caso y anota el motivo en la
auditoría.

#### Scenario: Otros roles

- **GIVEN** una suscriptora y una persona de Gobierno IA
- **WHEN** intentan guardar o retirar un caso
- **THEN** se responde 403

Prueba: `backend/tests/test_golden.py::test_only_senior_underwriting_saves_and_withdraws`

#### Scenario: Sénior sin autorización en el ramo

- **GIVEN** un sénior con límite 0 en Life
- **WHEN** intenta guardar un Expediente de Life
- **THEN** se responde 403

Prueba: `backend/tests/test_golden.py::test_a_senior_without_authority_in_the_product_saves_nothing`

### Requirement: Guardar el tipo correcto de un documento

Suscripción sénior DEBE (SHALL) poder guardar qué es de verdad un documento de un Expediente de Property o Life, tras revisar su texto anonimizado. El caso DEBE (SHALL) contar solo
en las evaluaciones de la Clasificación, y el Expediente NO DEBE (SHALL NOT) cambiar.

#### Scenario: Se guarda lo revisado

- **GIVEN** la vista previa del texto anonimizado
- **WHEN** la persona guarda ese mismo texto y tipo
- **THEN** queda como Caso guardado; si algo ha cambiado, se responde 409

Prueba: `backend/tests/test_golden.py::test_a_right_type_is_saved_only_after_a_person_reads_the_text`

#### Scenario: Error de hoy

- **GIVEN** un tipo distinto del que propone la versión activa
- **WHEN** se pide la vista previa
- **THEN** se enseña qué propone hoy

Prueba: `backend/tests/test_golden.py::test_a_wrong_answer_of_the_ai_is_shown_before_saving`

#### Scenario: Cada caso con su agente

- **GIVEN** un caso de decisión y uno de tipo
- **WHEN** se evalúan la Ingesta y la Clasificación
- **THEN** cada una usa solo el suyo

Prueba: `backend/tests/test_golden.py::test_right_types_are_only_for_the_classification`

#### Scenario: Cuenta en la evaluación

- **GIVEN** un Caso guardado que la versión nueva falla
- **WHEN** se evalúa
- **THEN** no la supera

Prueba: `backend/tests/test_classification.py::test_a_saved_right_type_counts`
