# Especificación: Alertas

**Personas:** [Suscripción](../../../docs/personas.md#underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Finanzas](../../../docs/personas.md#finance), [Gobierno IA](../../../docs/personas.md#ai_governance)

## Purpose

Avisar de lo que necesita a una persona sin cansarla con avisos repetidos.

## Requirements

### Requirement: Situaciones que abren una alerta

El sistema DEBE (SHALL) abrir una alerta cuando la tasa de desacuerdo de un ramo supera el 12 % con al menos 10 revisiones, hay plazos vencidos en una Cola humana, un agente está en pausa, falla un proveedor del modelo, un cambio aprendido empeora la lectura o la cadena de auditoría está rota.

#### Scenario: Pocas revisiones

- **GIVEN** 9 revisiones QA, todas en desacuerdo
- **WHEN** se mide la tasa
- **THEN** no hay alerta

Prueba: `backend/tests/test_alerts.py::test_override_rate_alerts_only_with_enough_reviews`

#### Scenario: Muchos plazos vencidos

- **GIVEN** 40 Expedientes vencidos en la misma cola
- **WHEN** se mide la plataforma
- **THEN** hay una sola alerta con el recuento

Prueba: `backend/tests/test_alerts.py::test_late_cases_are_one_alert_per_queue`

#### Scenario: Un cambio aprendido que empeora

- **GIVEN** un cambio en vigor con el que se corrige más el dato que en los 30 días anteriores
- **WHEN** se revisan las alertas
- **THEN** se abre una con las dos cifras

Prueba: `backend/tests/test_learning.py::test_it_warns_if_the_data_is_corrected_more_than_before`

### Requirement: Avisar sin cansar

El sistema DEBE (SHALL) avisar al abrir una alerta y volver a hacerlo solo si el recuento se duplica, si sube de gravedad o si es crítica y nadie la ha visto en 4 horas. Al pasar la situación la alerta se cierra sola, y si vuelve antes de una hora se reabre sin avisar.

#### Scenario: Alerta vista

- **GIVEN** una alerta marcada como vista
- **WHEN** la situación sigue igual
- **THEN** no se vuelve a avisar

Prueba: `backend/tests/test_alerts.py::test_a_situation_that_does_not_worsen_is_not_notified_twice`

#### Scenario: Recordatorio, empeoramiento y vaivén

- **GIVEN** una alerta crítica que nadie ha visto
- **WHEN** pasan 4 horas, o el recuento se duplica, o se cierra y vuelve enseguida
- **THEN** avisa en los dos primeros casos y no en el tercero

Prueba: `backend/tests/test_alerts.py::test_reminder_escalation_and_flapping`

### Requirement: Rastro de los avisos

El sistema DEBE (SHALL) anotar en la auditoría cada aviso y quién marca una alerta como vista.

#### Scenario: Se abre y se cierra

- **GIVEN** un Kill Switch activado
- **WHEN** se evalúa dos veces y después se libera
- **THEN** consta un solo aviso y la alerta queda cerrada

Prueba: `backend/tests/test_alerts.py::test_evaluate_opens_closes_and_audits`
