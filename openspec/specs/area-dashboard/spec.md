# Especificación: Resumen del área

**Personas:** [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Siniestros sénior](../../../docs/personas.md#senior_claims), [Finanzas sénior](../../../docs/personas.md#senior_finance), [Superusuario](../../../docs/personas.md#superuser)

## Purpose

Que el sénior de cada área vea de un vistazo qué espera, qué se retrasa y cómo trabaja su equipo.

## Requirements

### Requirement: Un resumen para el sénior de cada área

El sistema DEBE (SHALL) dar a cada sénior un resumen de su área y NO DEBE (SHALL NOT) enseñarle el de otra. Es su pantalla de inicio. El Superusuario puede consultar los tres.

#### Scenario: Cada sénior, el suyo

- **GIVEN** las sesiones de Carlos, Rosa y Pablo
- **WHEN** entran en el Resumen del área
- **THEN** cada uno ve el de suscripción, siniestros o Finanzas, y pedir el de otra área responde 403

Prueba: `backend/tests/test_dashboard.py::test_each_senior_only_sees_their_area`

#### Scenario: Quien no es sénior

- **GIVEN** las sesiones de Ana, Laura, David y Alex
- **WHEN** piden el resumen
- **THEN** se responde 403 y su menú no lo ofrece

Prueba: `backend/tests/test_dashboard.py::test_each_senior_only_sees_their_area`

#### Scenario: Superusuario

- **GIVEN** la sesión del Superusuario
- **WHEN** elige un área
- **THEN** ve el resumen de esa área

Prueba: `backend/tests/test_dashboard.py::test_the_superuser_chooses_the_area`

### Requirement: Lo que espera ahora

El resumen DEBE (SHALL) decir cuántos Expedientes esperan una decisión, cuántos tienen el plazo vencido y cuántos vencen en menos de una hora, y enlazar con los más urgentes.

#### Scenario: Vencido y a punto de vencer

- **GIVEN** un Expediente vencido, otro al que le quedan 30 minutos y otro al que le quedan 5 horas
- **WHEN** se consulta el resumen
- **THEN** cuenta tres pendientes, uno vencido y uno a punto de vencer

Prueba: `backend/tests/test_dashboard.py::test_queue_tells_late_from_almost_late`

#### Scenario: Del resumen al Expediente

- **GIVEN** un Expediente entre los más urgentes
- **WHEN** el sénior pulsa su nombre
- **THEN** se abre en la cola de su área

Prueba: `e2e/portal.mjs`

### Requirement: Cómo va el periodo

El resumen DEBE (SHALL) calcular, para 7 o 30 días naturales de Madrid, lo recibido, lo cerrado con y sin intervención, el tiempo hasta decidir y lo que ha decidido cada persona. Las cifras DEBEN (SHALL) cuadrar con la gráfica por día.

#### Scenario: Cambio de periodo

- **GIVEN** un siniestro cerrado hace 20 días y dos de hoy
- **WHEN** se elige 7 días en vez de 30
- **THEN** el de hace 20 días deja de contar en los importes, y la suma de los días coincide con lo cerrado

Prueba: `backend/tests/test_dashboard.py::test_claims_follow_the_period`

#### Scenario: Cambio de día en Madrid

- **GIVEN** un Expediente cerrado a las 22:30 UTC de un día de verano
- **WHEN** se dibuja la gráfica
- **THEN** cuenta en el día siguiente, y los días sin actividad salen con cero

Prueba: `backend/tests/test_dashboard.py::test_days_are_those_of_madrid_and_none_is_missing`

#### Scenario: Espera al bróker

- **GIVEN** un Expediente que estuvo en la Cola humana, esperó seis horas al bróker y volvió a ella
- **WHEN** se calcula el tiempo hasta decidir
- **THEN** no cuentan las horas de espera al bróker

Prueba: `backend/tests/test_dashboard.py::test_time_waiting_for_the_broker_does_not_count`

### Requirement: Motivos sin datos del Expediente

El resumen DEBE (SHALL) contar por qué llegan los Expedientes a una persona, y NO DEBE (SHALL NOT) incluir en esa cuenta importes, nombres ni citas de un Expediente.

#### Scenario: El mismo motivo con datos distintos

- **GIVEN** dos Expedientes con «Lectura dudosa» en datos distintos
- **WHEN** se cuentan los motivos
- **THEN** sale «Lectura dudosa» con dos Expedientes

Prueba: `backend/tests/test_dashboard.py::test_reasons_are_counted_without_the_details_of_each_case`

#### Scenario: Importes y citas

- **GIVEN** un motivo con un importe o con una frase del documento
- **WHEN** se cuenta
- **THEN** no aparecen ni el importe ni la frase

Prueba: `backend/tests/test_dashboard.py::test_a_reason_is_told_without_figures_or_quotes`

### Requirement: Lo propio de cada área

El resumen DEBE (SHALL) añadir en suscripción el resultado por Ramo y el Override rate; en siniestros, el Semáforo de fraude y los derivados a SIU; y en Finanzas, el Tope diario consumido, los pagos a falta de la segunda firma y los cobros en tránsito.

#### Scenario: Suscripción

- **GIVEN** solicitudes de dos Ramos, un Suplemento pendiente y un rechazo de Carlos
- **WHEN** Carlos consulta el resumen
- **THEN** cada Ramo y los Suplementos tienen su fila, y el rechazo cuenta como suyo

Prueba: `backend/tests/test_dashboard.py::test_underwriting_counts_every_line_and_who_decided`

#### Scenario: Siniestros

- **GIVEN** un siniestro en verde pagado y otro en rojo derivado a SIU
- **WHEN** Rosa consulta el resumen
- **THEN** ve uno en cada color y uno derivado

Prueba: `backend/tests/test_dashboard.py::test_claims_follow_the_period`

#### Scenario: Finanzas

- **GIVEN** un pago automático, uno con dos firmas, otro con una sola y un cobro en tránsito
- **WHEN** Pablo consulta el resumen
- **THEN** ve lo gastado del Tope diario, lo pagado de cada forma, un pago a falta de la segunda firma y un cobro en tránsito

Prueba: `backend/tests/test_dashboard.py::test_finance_shows_what_waits_and_what_was_paid`
