## RENAMED Requirements

- FROM: `### Requirement: Superusuario de solo lectura`
- TO: `### Requirement: El superusuario no decide`

## MODIFIED Requirements

### Requirement: El superusuario no decide

El superusuario DEBE (SHALL) poder consultar todo y gestionar los usuarios, y NO DEBE (SHALL NOT) aprobar, corregir, configurar ni borrar
nada más, para que no sirva de atajo a los límites de cada persona ni a los 4 ojos. Puede manejar el simulador, que actúa como
bróker, firmante o banco.

#### Scenario: Consulta

- **GIVEN** la sesión del superusuario
- **WHEN** consulta cualquier ruta de lectura de la API
- **THEN** ninguna se la niega

Prueba: `backend/tests/test_access.py::test_the_superuser_reads_everything`

#### Scenario: Cambio

- **GIVEN** la sesión del superusuario
- **WHEN** intenta cualquier operación que no sea de usuarios, del simulador ni probar un PDF
- **THEN** se responde 403

Prueba: `backend/tests/test_access.py::test_the_superuser_only_changes_users`

## ADDED Requirements

### Requirement: Gestión de usuarios

El superusuario, y nadie más, DEBE (SHALL) poder añadir, editar, borrar y recuperar usuarios. Cada persona tiene un único perfil de una
lista cerrada, y cada cambio queda en la auditoría.

#### Scenario: Otro rol

- **GIVEN** las sesiones de suscripción, siniestros y Gobierno IA
- **WHEN** piden la lista de usuarios o intentan crear uno
- **THEN** se responde 403

Prueba: `backend/tests/test_users.py::test_the_others_cannot_manage_users`

#### Scenario: Alta

- **GIVEN** una persona recién creada con perfil de suscripción
- **WHEN** intenta aprobar un Expediente
- **THEN** entra en el portal, pero no puede decidir hasta que Gobierno IA le fija un límite

Prueba: `backend/tests/test_users.py::test_a_new_user_enters_but_cannot_decide_until_given_a_limit`

#### Scenario: Datos no válidos

- **GIVEN** un usuario repetido, reservado para el sistema o mal escrito, un nombre vacío o un perfil que no existe
- **WHEN** se intenta crear
- **THEN** se rechaza y no se guarda nada

Prueba: `backend/tests/test_users.py::test_a_bad_user_is_not_created`

#### Scenario: Cambio de área

- **GIVEN** una suscriptora con límites
- **WHEN** pasa a siniestros
- **THEN** pierde los límites de suscripción

Prueba: `backend/tests/test_users.py::test_leaving_an_area_removes_its_limits`

#### Scenario: Siempre queda un superusuario

- **GIVEN** un superusuario
- **WHEN** intenta borrarse o cambiar su perfil, o dos se borran el uno al otro a la vez
- **THEN** se rechaza lo que dejaría la plataforma sin ninguno

Prueba: `backend/tests/test_users.py::test_there_is_always_a_superuser`

### Requirement: Permisos actuales en cada petición

El sistema DEBE (SHALL) aplicar a cada petición el perfil que la persona tiene en ese momento, y no el de cuando abrió la sesión.

#### Scenario: Sesión abierta

- **GIVEN** una suscriptora con la sesión abierta
- **WHEN** cambia de perfil y después se la borra
- **THEN** su sesión toma el perfil nuevo y luego deja de valer, en el portal y al descifrar en Temporal UI

Prueba: `backend/tests/test_users.py::test_an_open_session_follows_the_changes`

### Requirement: Borrar a una persona conserva su rastro

Quien se borra DEBE (SHALL) perder el acceso, el reparto y la Autorización, y conservar su nombre en lo que hizo. NO DEBE (SHALL NOT)
borrarse, ni pasar a otra área, a quien tiene Expedientes pendientes a su cargo.

#### Scenario: Borrada y recuperada

- **GIVEN** una suscriptora que ya decidió un Expediente
- **WHEN** se la borra
- **THEN** no recibe más, su nombre sigue en los que decidió y nadie puede reutilizar su usuario; al recuperarla vuelve con sus límites

Prueba: `backend/tests/test_users.py::test_a_deleted_user_gets_nothing_and_keeps_the_name`

#### Scenario: Con Expedientes pendientes

- **GIVEN** una suscriptora Responsable de un Expediente en la Cola humana o Esperando al bróker
- **WHEN** se la intenta borrar o pasar a siniestros
- **THEN** se rechaza hasta que un sénior lo reasigne

Prueba: `backend/tests/test_users.py::test_nobody_leaves_with_pending_cases`
