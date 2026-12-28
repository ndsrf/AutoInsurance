## ADDED Requirements

### Requirement: Lectura perdida

Mientras lee un documento, el Agente de extracción DEBE (SHALL) dar señales de vida a Temporal. Si pasan 30 segundos
sin ninguna, la lectura se repite sin esperar a su plazo total de 200 segundos, hasta tres intentos en total.

#### Scenario: El worker nunca recibió la lectura

- **GIVEN** una lectura asignada a un worker que no la recibió
- **WHEN** pasan 30 segundos sin señales
- **THEN** otro intento lee el documento y el Expediente sigue su curso, sin pasar por la Cola humana

Prueba: `backend/tests/test_heartbeats.py::test_a_lost_reading_is_retried_without_waiting_for_the_deadline`

#### Scenario: Lectura lenta que sigue viva

- **GIVEN** un modelo que tarda más de 30 segundos en responder, dentro del plazo total
- **WHEN** el worker sigue dando señales
- **THEN** la lectura termina en su primer intento y el modelo se llama una sola vez

Prueba: `backend/tests/test_heartbeats.py::test_a_slow_reading_is_not_repeated`

#### Scenario: Señales que llegan a tiempo

- **GIVEN** la configuración de `worker-llm`
- **WHEN** se compara cada cuánto envía señales con el aviso de 30 segundos
- **THEN** caben al menos cinco envíos en cada aviso, de modo que perder uno no repite la lectura

Prueba: `backend/tests/test_heartbeats.py::test_several_heartbeats_fit_in_the_timeout`

#### Scenario: Intento dado por perdido que sigue vivo

- **GIVEN** un intento que Temporal ya dio por perdido y que sigue esperando al modelo
- **WHEN** intenta dar la siguiente señal
- **THEN** se cancela y su resultado no llega al Expediente

Prueba: `backend/tests/test_heartbeats.py::test_a_superseded_attempt_is_cancelled`

#### Scenario: Tres lecturas perdidas

- **GIVEN** una lectura que se pierde en sus tres intentos
- **WHEN** vence el último aviso
- **THEN** el Expediente queda en la Cola humana con el motivo «El agente de extracción no responde»

Prueba: `backend/tests/test_heartbeats.py::test_three_lost_readings_go_to_the_human_queue`

#### Scenario: Carga sin lecturas agotadas

- **GIVEN** la plataforma arrancada, con una o varias copias de los workers
- **WHEN** entran cien Expedientes seguidos
- **THEN** ninguno acaba en la Cola humana por lecturas perdidas y el resultado dice cuántas se repitieron

Prueba: `scripts/load.py`
