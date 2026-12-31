## MODIFIED Requirements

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
