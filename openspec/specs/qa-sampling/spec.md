# Especificación: QA Sampling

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
