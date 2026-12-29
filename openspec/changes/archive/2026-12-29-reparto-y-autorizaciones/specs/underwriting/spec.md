## MODIFIED Requirements

### Requirement: Aprobación y rechazo automáticos

El Motor de reglas DEBE (SHALL) emitir sin intervención solo las solicitudes dentro de apetito y con datos fiables, y rechazar las excluidas de Property.

#### Scenario: Property dentro de apetito

- **GIVEN** una oficina con todos los datos verificados y suma inferior a 3.000.000 EUR
- **WHEN** el workflow termina
- **THEN** el PAS recibe la póliza y el Expediente queda en `PENDING_SIGNATURE`

Prueba: `backend/tests/test_workflows.py::test_property_auto_approval_goes_to_pas_pending_signature`

#### Scenario: Actividad excluida

- **GIVEN** una solicitud de fabricación de pirotecnia
- **WHEN** el workflow la evalúa
- **THEN** queda en `REJECTED`, se avisa al bróker y no se crea póliza

Prueba: `backend/tests/test_workflows.py::test_auto_reject_notifies_and_never_reaches_pas`

#### Scenario: Zona sin cobertura

- **GIVEN** una dirección marcada sin cobertura
- **WHEN** se evalúa
- **THEN** la decisión es rechazo automático

Prueba: `backend/tests/test_rules.py::test_property_routes`

### Requirement: Límites que obligan a revisar

Una solicitud DEBE (SHALL) pasar a la Cola humana si supera 3.000.000 EUR en Property o 300.000 EUR de capital en Life, o si presenta una señal de riesgo que las reglas no resuelven.

#### Scenario: Señales en Property

- **GIVEN** una suma de 3.000.001 EUR, un año que difiere de Catastro en más de dos, una dirección desconocida o riesgo alto de inundación
- **WHEN** se evalúa
- **THEN** pasa a revisión humana

Prueba: `backend/tests/test_rules.py::test_property_routes`

#### Scenario: Señales en Life

- **GIVEN** un capital de 300.001 EUR, antecedentes médicos, un índice de masa corporal de 30, 71 años o una profesión excluida
- **WHEN** se evalúa
- **THEN** pasa a revisión humana

Prueba: `backend/tests/test_rules.py::test_life_routes`

### Requirement: Decisión humana

El workflow DEBE (SHALL) validar que decide el Responsable, su Autorización, la justificación y las firmas antes de aceptar una decisión, y exigir 4 ojos cuando la suma supere 10.000.000 EUR en Property.

#### Scenario: Aprobación con prima ajustada

- **GIVEN** una solicitud de Life en la Cola humana
- **WHEN** una suscriptora aprueba con otra prima y justificación
- **THEN** la póliza se emite con esa prima y actuando en su nombre; un rol de siniestros o un rechazo sin justificar se rechazan

Prueba: `backend/tests/test_workflows.py::test_human_approval_acts_on_behalf_of_the_underwriter`

#### Scenario: Alta suma

- **GIVEN** una solicitud de 12.500.000 EUR
- **WHEN** la misma persona intenta firmar dos veces
- **THEN** la segunda firma se rechaza y la póliza solo se emite con otra persona

Prueba: `backend/tests/test_workflows.py::test_high_sum_needs_two_different_underwriters`

## ADDED Requirements

### Requirement: En Life solo rechaza una persona

En Life, una exclusión de las reglas DEBE (SHALL) quedar como propuesta de rechazo en la Cola humana. El sistema NO DEBE (SHALL NOT) rechazar la solicitud sin una persona.

#### Scenario: Edad o profesión excluidas

- **GIVEN** una solicitud de Life con 71 años o con una profesión excluida
- **WHEN** se evalúa
- **THEN** espera a una persona con el motivo «Propuesta de rechazo», y solo se rechaza cuando esa persona lo decide

Prueba: `backend/tests/test_authority.py::test_life_is_never_rejected_without_a_person`

### Requirement: Autorización por persona y ramo

Cada suscriptor DEBE (SHALL) tener un límite de suma asegurada en cada ramo. Con límite 0, o sin límite, NO DEBE (SHALL NOT) decidir, corregir, pedir datos ni reasignar en ese ramo, sea cual sea su rol. Para aprobar, el límite DEBE (SHALL) cubrir la suma entera.

#### Scenario: Un sénior sin autorización en el ramo

- **GIVEN** Carlos, sénior con 25.000.000 EUR en Property y 0 en Life
- **WHEN** intenta actuar sobre un Expediente de Life
- **THEN** la API responde 403 sin llegar al workflow

Prueba: `backend/tests/test_authority.py::test_the_api_refuses_before_reaching_the_workflow`

#### Scenario: Le quitan el límite con el Expediente asignado

- **GIVEN** un Expediente asignado a una persona a la que después se le reduce o se le quita el límite
- **WHEN** intenta decidir
- **THEN** el workflow lee el límite de ese momento y lo rechaza

Prueba: `backend/tests/test_authority.py::test_the_limit_is_read_again_when_deciding`

#### Scenario: Dos firmas no suman

- **GIVEN** una solicitud de 12.500.000 EUR y una suscriptora con límite de 5.000.000 EUR
- **WHEN** se reúnen las dos firmas
- **THEN** cada una es de una persona cuyo límite cubre los 12.500.000 EUR

Prueba: `backend/tests/test_authority.py::test_each_signature_needs_its_own_limit`

#### Scenario: Los datos cambian mientras se firma

- **GIVEN** una firma en curso
- **WHEN** entra antes una corrección de la suma
- **THEN** la firma se rechaza, porque se dio sobre otros datos

Prueba: `backend/tests/test_authority.py::test_a_decision_does_not_cover_data_that_changed_meanwhile`

### Requirement: Reparto por carga

Cada Expediente que espera a una persona DEBE (SHALL) tener un Responsable: quien esté disponible, tenga límite suficiente en el ramo y lleve menos Carga. La Carga DEBE (SHALL) tener en cuenta la dificultad y el plazo de cada Expediente. Solo el Responsable decide, corrige o pide datos.

#### Scenario: Va a quien tiene menos carga

- **GIVEN** varias personas con distinta Carga, límite y disponibilidad
- **WHEN** se reparte un Expediente
- **THEN** le toca a la de menos Carga entre las que pueden llevarlo

Prueba: `backend/tests/test_authority.py::test_the_least_loaded_expert_who_can_gets_it`

#### Scenario: Un caso difícil o urgente pesa más

- **GIVEN** un Expediente con más motivos, dos firmas o el plazo cerca
- **WHEN** se calcula la Carga
- **THEN** cuenta más que uno sencillo

Prueba: `backend/tests/test_authority.py::test_a_hard_or_urgent_case_weighs_more`

#### Scenario: Seis a la vez

- **GIVEN** seis Expedientes de Property y tres personas que pueden llevarlos
- **WHEN** se reparten
- **THEN** cada una recibe dos

Prueba: `backend/tests/test_authority.py::test_cases_are_spread_by_load`

#### Scenario: Otra persona intenta decidir

- **GIVEN** un Expediente asignado a Ana
- **WHEN** Carlos, que también tiene límite, intenta decidirlo
- **THEN** se rechaza y se dice a quién está asignado

Prueba: `backend/tests/test_authority.py::test_only_the_assigned_person_acts`

#### Scenario: Una corrección supera el límite

- **GIVEN** un Expediente asignado a quien puede decidir hasta 5.000.000 EUR
- **WHEN** corrige la suma y pasa de su límite
- **THEN** el Expediente cambia a una persona que sí puede

Prueba: `backend/tests/test_authority.py::test_a_correction_beyond_the_limit_changes_hands`

#### Scenario: Nadie puede llevarlo

- **GIVEN** un Expediente que ninguna persona disponible puede aprobar
- **WHEN** se reparte
- **THEN** queda sin asignar en la Cola humana y nadie lo decide hasta que alguien pueda

Prueba: `backend/tests/test_authority.py::test_without_anyone_able_it_waits_unassigned`

#### Scenario: Fuera del reparto

- **GIVEN** una persona que se marca como no disponible
- **WHEN** entran Expedientes nuevos
- **THEN** no recibe ninguno, y los que ya tenía siguen siendo suyos

Prueba: `backend/tests/test_authority.py::test_someone_away_gets_no_new_cases`

### Requirement: Reasignar un Expediente

Suscripción sénior DEBE (SHALL) poder reasignar un Expediente, con un motivo, solo en los ramos en los que tiene Autorización y solo a quien pueda llevarlo.

#### Scenario: Un sénior lo pasa a otra persona

- **GIVEN** un Expediente de Property asignado a Ana
- **WHEN** Marta, sénior con Autorización en Property, lo reasigna
- **THEN** pasa a otra persona con límite y queda anotado quién lo hizo y por qué; una sénior sin Autorización en Property no puede

Prueba: `backend/tests/test_authority.py::test_a_senior_reassigns_within_their_products`

### Requirement: Los límites los fija quien no suscribe

Solo Gobierno IA DEBE (SHALL) cambiar un límite, con un motivo que queda en la auditoría. Nadie cambia el suyo.

#### Scenario: Suscripción intenta cambiar un límite

- **GIVEN** la sesión de Ana o la de Carlos
- **WHEN** intentan cambiar un límite
- **THEN** se responde 403

Prueba: `backend/tests/test_authority.py::test_only_governance_sets_limits_and_never_its_own`
