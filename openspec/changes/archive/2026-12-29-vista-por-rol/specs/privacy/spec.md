## ADDED Requirements

### Requirement: Cada persona ve solo lo de su rol

El portal y la API DEBEN (SHALL) enseñar a cada persona solo las pantallas y los datos que su rol necesita, según una única
tabla. Gobierno IA supervisa a los agentes y NO DEBE (SHALL NOT) ver Expedientes, pólizas, Lecturas, pagos ni el simulador.

#### Scenario: Menú de cada persona

- **GIVEN** las sesiones de Alex, Ana y Laura
- **WHEN** se arma su menú
- **THEN** Alex ve Gobierno IA y no Pólizas, Ana lo de suscripción y Laura lo de siniestros; Equipo lo ven las tres

Prueba: `backend/tests/test_access.py::test_the_menu_only_offers_what_the_role_can_see`

#### Scenario: Gobierno IA pide una póliza a la API

- **GIVEN** la sesión de Alex
- **WHEN** pide Expedientes, documentos, pólizas, Lecturas o pagos sin pasar por el portal
- **THEN** se responde 403

Prueba: `backend/tests/test_access.py::test_governance_cannot_read_customer_data`

#### Scenario: Pantalla nueva

- **GIVEN** una pantalla del portal que no está en la tabla
- **WHEN** se ejecutan los tests
- **THEN** fallan hasta que se decide quién la ve

Prueba: `backend/tests/test_access.py::test_every_screen_of_the_portal_is_in_the_table`

#### Scenario: Historial en Temporal

- **GIVEN** la sesión de Alex abierta en el portal
- **WHEN** Temporal UI pide descifrar un Expediente
- **THEN** se le niega; suscripción descifra lo suyo y el superusuario, todo

Prueba: `backend/tests/test_access.py::test_temporal_is_decoded_with_the_same_permissions`

#### Scenario: Casos del simulador

- **GIVEN** una tramitadora de siniestros
- **WHEN** abre el simulador
- **THEN** solo le ofrece siniestros y primas

Prueba: `backend/tests/test_access.py::test_the_simulator_only_offers_the_kinds_the_person_sees`

### Requirement: Superusuario de solo lectura

El superusuario DEBE (SHALL) poder consultar todo y NO DEBE (SHALL NOT) aprobar, corregir, configurar ni borrar nada, para que no
sirva de atajo a los límites de cada persona ni a los 4 ojos. Puede manejar el simulador, que actúa como bróker, firmante o banco.

#### Scenario: Consulta

- **GIVEN** la sesión del superusuario
- **WHEN** consulta cualquier ruta de lectura de la API
- **THEN** ninguna se la niega

Prueba: `backend/tests/test_access.py::test_the_superuser_reads_everything`

#### Scenario: Cambio

- **GIVEN** la sesión del superusuario
- **WHEN** intenta cualquier operación que no sea del simulador ni probar un PDF
- **THEN** se responde 403

Prueba: `backend/tests/test_access.py::test_the_superuser_changes_nothing`
