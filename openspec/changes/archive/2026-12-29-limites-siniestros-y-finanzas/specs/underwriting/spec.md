## RENAMED Requirements

- FROM: `### Requirement: Los límites los fija quien no suscribe`
- TO: `### Requirement: Los límites los fija quien no decide`

## MODIFIED Requirements

### Requirement: Los límites los fija quien no decide

Solo Gobierno IA DEBE (SHALL) cambiar un límite, en cualquier área, con un motivo que queda en la auditoría. Nadie cambia el suyo. Una persona solo DEBE (SHALL) tener límite en las áreas de su rol.

#### Scenario: Suscripción intenta cambiar un límite

- **GIVEN** la sesión de Ana o la de Carlos
- **WHEN** intentan cambiar un límite
- **THEN** se responde 403

Prueba: `backend/tests/test_authority.py::test_only_governance_sets_limits_and_never_its_own`

#### Scenario: Cada equipo ve sus límites

- **GIVEN** personas de suscripción, siniestros y Finanzas
- **WHEN** abren la pantalla «Equipo»
- **THEN** cada una ve a quienes comparten su rol, Gobierno IA ve a todas, y no se puede dar un límite en un área ajena al rol

Prueba: `backend/tests/test_authority.py::test_each_person_sees_the_limits_of_their_colleagues`
