## ADDED Requirements

### Requirement: Nombres y domicilios ocultos al modelo

El sistema DEBE (SHALL) sustituir por marcadores los nombres y domicilios que el documento identifica con su rótulo, en todos los sitios donde se repitan.

#### Scenario: Nombre repetido en el texto

- **GIVEN** un documento que nombra al tomador dos veces
- **WHEN** se envía al modelo
- **THEN** el nombre no aparece

Prueba: `backend/tests/test_agent.py::test_names_and_addresses_are_hidden_wherever_they_repeat`

### Requirement: Descifrado solo en su namespace

El Codec Server DEBE (SHALL) negarse a descifrar un dato pedido desde un namespace que no es el de su Expediente.

#### Scenario: Otro namespace

- **GIVEN** un Expediente de Life
- **WHEN** se pide su dato desde siniestros
- **THEN** se rechaza

Prueba: `backend/tests/test_controls.py::test_a_key_is_only_decoded_in_the_namespace_of_its_case`

### Requirement: Auditoría encadenada y sin cambios

El registro de auditoría DEBE (SHALL) rechazar cambios y borrados, encadenar cada entrada con un hash y copiarse por tramos al almacenamiento inmutable. Los servicios entran con un usuario de base de datos que no puede desactivar esa protección.

#### Scenario: Copia por tramos

- **GIVEN** tres entradas sin archivar
- **WHEN** pasa el archivador
- **THEN** quedan en un tramo inmutable y no se repiten

Prueba: `backend/tests/test_controls.py::test_the_audit_log_is_copied_to_worm_in_segments`
