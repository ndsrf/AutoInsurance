# Especificación: Privacidad y protección del dato

## Purpose

Reducir los datos personales que ve el modelo, cifrar lo que se guarda y permitir dejar ilegible lo de un cliente.

## Requirements

### Requirement: PII oculta al modelo

El sistema DEBE (SHALL) sustituir IBAN, NIF, correo y teléfono por marcadores antes de llamar al modelo y restaurarlos después.

#### Scenario: Parte de siniestro

- **GIVEN** un documento con NIF e IBAN
- **WHEN** se extrae
- **THEN** el modelo solo recibe marcadores y el resultado conserva los valores

Prueba: `backend/tests/test_agent.py::test_agent_never_sees_personal_data`

#### Scenario: Importes y pólizas

- **GIVEN** un texto con importes, pólizas, teléfono y correo
- **WHEN** se redacta
- **THEN** solo se ocultan teléfono y correo

Prueba: `backend/tests/test_agent.py::test_redaction_leaves_amounts_and_policies_alone`

### Requirement: Historial cifrado y borrable

Los payloads de Temporal DEBEN (SHALL) ir cifrados con la clave del Expediente, de modo que al destruirla sean ilegibles.

#### Scenario: Crypto-shredding

- **GIVEN** un Expediente de Life terminado
- **WHEN** se inspecciona el historial y se destruye la clave
- **THEN** no aparecen nombre ni NIF y el resultado ya no se puede leer

Prueba: `backend/tests/test_workflows.py::test_history_is_encrypted_and_shredding_makes_it_unreadable`

### Requirement: Borrado solo por Gobierno

Solo el rol de Gobierno IA DEBE (SHALL) poder borrar un cliente.

#### Scenario: Rol ajeno

- **GIVEN** una tramitadora de siniestros
- **WHEN** pide el borrado de un cliente
- **THEN** se responde 403; Gobierno lo consigue y el historial queda ilegible

Prueba: `scripts/run_demo.py`

### Requirement: Archivo inmutable

El sistema DEBE (SHALL) archivar en el bucket WORM el historial de los Expedientes cerrados. Con varias copias del
archivador, cada Expediente lo archiva una sola.

#### Scenario: Expediente cerrado

- **GIVEN** un Expediente terminado
- **WHEN** pasa el archivador
- **THEN** figura como archivado

Prueba: `scripts/run_demo.py`

#### Scenario: Dos archivadores a la vez

- **GIVEN** dos copias del archivador y un Expediente cerrado
- **WHEN** las dos intentan archivarlo
- **THEN** solo una escribe en el bucket

Prueba: `backend/tests/test_scaling.py::test_two_archivers_store_a_case_once`

#### Scenario: Lista atrasada

- **GIVEN** un archivador que leyó la lista de pendientes antes de que otro archivara un Expediente
- **WHEN** le llega el turno a ese Expediente
- **THEN** no lo vuelve a escribir

Prueba: `backend/tests/test_scaling.py::test_a_stale_list_does_not_archive_again`

### Requirement: Sesión obligatoria

La API del portal DEBE (SHALL) rechazar las peticiones sin sesión.

#### Scenario: Sin token

- **GIVEN** una petición sin token a `/cases`
- **WHEN** llega al gateway
- **THEN** se responde 401

Prueba: `scripts/run_demo.py`

### Requirement: Casos guardados sin datos personales

Antes de guardar un caso, el sistema DEBE (SHALL) sustituir en el texto del documento, el título y los datos esperados lo que
identifica a alguien: nombres, NIF, direcciones, contactos, cuentas, referencias y el día y mes de las fechas. NO DEBE (SHALL NOT)
guardar el PDF, las citas originales ni una referencia al Expediente o al cliente.

#### Scenario: El agente lo lee igual

- **GIVEN** solicitudes de Property y Life en cuatro maquetaciones, una escaneada
- **WHEN** se anonimizan
- **THEN** no queda el tomador, el NIF ni la dirección, y el Agente de extracción obtiene los mismos datos de riesgo

Prueba: `backend/tests/test_golden.py::test_an_anonymous_case_is_read_like_the_original`

#### Scenario: Texto libre

- **GIVEN** frases con familiares, médicos, hospitales, calles, teléfonos o fechas
- **WHEN** se anonimizan
- **THEN** lo que identifica a alguien no queda en el texto

Prueba: `backend/tests/test_golden.py::test_free_text_does_not_identify_anyone`

#### Scenario: Una palabra dudosa

- **GIVEN** un nombre al principio de una frase, que no se distingue de otra palabra
- **WHEN** se enseña la vista previa
- **THEN** se avisa de esa palabra y la persona puede ocultarla

Prueba: `backend/tests/test_golden.py::test_a_doubtful_word_is_reported_and_a_person_can_hide_it`

#### Scenario: Título y datos esperados

- **GIVEN** un título y unos antecedentes que nombran a personas
- **WHEN** se anonimizan
- **THEN** los nombres tampoco quedan ahí

Prueba: `backend/tests/test_golden.py::test_title_and_expected_values_are_anonymised_too`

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
