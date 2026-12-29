## ADDED Requirements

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
