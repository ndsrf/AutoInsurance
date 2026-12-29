# Especificación: Historial de pólizas

**Personas:** [Suscripción](../../../docs/personas.md#underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Finanzas](../../../docs/personas.md#finance), [Superusuario](../../../docs/personas.md#superuser)

## Purpose

Saber qué le ha pasado a una póliza, a un siniestro o a un pago, y qué parte fue automática y cuál hizo una persona.

## Requirements

### Requirement: Historial de una póliza

El sistema DEBE (SHALL) mostrar en orden todos los pasos de una póliza: su solicitud, sus Suplementos, siniestros,
pagos y primas, y lo que solo sabe el PAS, como la firma externa.

#### Scenario: Póliza emitida, firmada y cobrada

- **GIVEN** una póliza emitida por la plataforma, firmada y con la prima conciliada
- **WHEN** se consulta su historial
- **THEN** aparecen la solicitud, la emisión, la firma y el cobro, cada uno una vez y en ese orden

Prueba: `backend/tests/test_history.py::test_policy_history_joins_cases_and_pas`

#### Scenario: Cartera inicial y firma rechazada

- **GIVEN** una póliza sin Expediente de origen cuya firma se rechazó
- **WHEN** se consulta su historial
- **THEN** consta su alta en la cartera inicial y el rechazo figura al final, sin fecha

Prueba: `backend/tests/test_history.py::test_initial_portfolio_and_rejected_signature`

#### Scenario: Recorrido completo

- **GIVEN** la plataforma arrancada y una póliza recién firmada
- **WHEN** se consulta su historial por API
- **THEN** la emisión figura como paso automático y la firma como paso de un tercero

Prueba: `scripts/run_demo.py`

### Requirement: Quién hizo cada paso

Cada paso DEBE (SHALL) indicar si fue automático, de una persona o de un tercero. El de una persona lleva su nombre.

#### Scenario: Expediente sin intervención

- **GIVEN** una solicitud aprobada sin intervención, enviada por una persona desde el simulador
- **WHEN** se consulta su historial
- **THEN** ningún paso se atribuye a esa persona

Prueba: `backend/tests/test_history.py::test_automatic_case_has_no_person`

#### Scenario: Pasos que siguen a una decisión

- **GIVEN** una solicitud que aprobaron dos personas
- **WHEN** se consulta su historial
- **THEN** cada firma lleva el nombre de quien firmó, y los pasos automáticos posteriores dicen a qué decisión siguen

Prueba: `backend/tests/test_history.py::test_steps_after_a_decision_name_who_decided`

#### Scenario: Lectura revisada

- **GIVEN** un siniestro cuya lectura revisó la tramitadora
- **WHEN** se consulta su historial
- **THEN** la revisión figura como paso suyo, con los campos mal leídos

Prueba: `backend/tests/test_history.py::test_reading_review_is_manual`

#### Scenario: Evento nuevo en un workflow

- **GIVEN** un workflow que anota un evento que el historial no conoce
- **WHEN** se ejecutan los tests
- **THEN** fallan hasta que se clasifica

Prueba: `backend/tests/test_history.py::test_every_workflow_event_is_classified`

### Requirement: Historial de un Expediente

Al abrir un Expediente, el portal DEBE (SHALL) mostrar su historial con la misma vista. Un siniestro y su orden de pago
comparten el suyo.

#### Scenario: Siniestro pagado

- **GIVEN** un siniestro con su orden de pago completada
- **WHEN** se abre cualquiera de los dos
- **THEN** se ven los pasos de ambos, y el final del pago una sola vez

Prueba: `backend/tests/test_history.py::test_claim_and_payout_share_one_history`

#### Scenario: Avisos al bróker

- **GIVEN** una petición de información al bróker y un aviso de aprobación
- **WHEN** se consulta el historial
- **THEN** la petición figura solo como paso de quien la hizo, y el aviso como paso automático

Prueba: `backend/tests/test_history.py::test_broker_notices_appear_once`

### Requirement: Permisos y privacidad

El historial NO DEBE (SHALL NOT) enseñar Expedientes que el rol no puede abrir, ni textos libres de un cliente borrado.

#### Scenario: Tramitadora de siniestros

- **GIVEN** una póliza con una solicitud, un Suplemento y un siniestro
- **WHEN** la consulta la tramitadora
- **THEN** ve los pasos del siniestro y la firma de la póliza, y que hay dos Expedientes ocultos

Prueba: `backend/tests/test_history.py::test_role_only_sees_its_cases`

#### Scenario: Cobro en un Expediente oculto

- **GIVEN** una prima conciliada en un Expediente que el rol no puede abrir
- **WHEN** se consulta el historial de la póliza
- **THEN** el cobro no se presenta como hecho por un tercero

Prueba: `backend/tests/test_history.py::test_a_hidden_premium_case_is_not_shown_as_external`

#### Scenario: Después de un Crypto-shredding

- **GIVEN** un Expediente de un cliente borrado
- **WHEN** se consulta su historial
- **THEN** se conservan los pasos y quién los hizo, sin justificaciones ni otros textos

Prueba: `backend/tests/test_history.py::test_shredded_case_keeps_steps_without_free_text`

### Requirement: Peticiones y respuestas en el historial

El Historial DEBE (SHALL) distinguir una petición automática, una enviada por una persona y la respuesta del bróker, que es de un tercero.

#### Scenario: Quién preguntó y quién contestó

- **GIVEN** un Expediente con una petición automática y su respuesta
- **WHEN** se consulta el Historial
- **THEN** la petición figura como automática y la respuesta como del bróker

Prueba: `backend/tests/test_requests.py::test_history_tells_who_asked_and_who_answered`

### Requirement: Referencia externa e interna de la póliza

Al emitir una póliza, el PAS DEBE (SHALL) asignarle una Referencia interna única, además de la externa (`POL-…`). La interna DEBE (SHALL)
verse en Pólizas y NO DEBE (SHALL NOT) salir en los avisos al bróker ni al cliente.

#### Scenario: Póliza recién emitida

- **GIVEN** una solicitud aprobada
- **WHEN** el PAS emite la póliza
- **THEN** la póliza tiene las dos referencias y el aviso al bróker solo lleva la externa

Prueba: `scripts/run_demo.py`

#### Scenario: En la pantalla

- **GIVEN** la pantalla Pólizas
- **WHEN** se abre una póliza
- **THEN** aparecen la referencia externa y la interna del PAS

Prueba: `e2e/portal.mjs`
