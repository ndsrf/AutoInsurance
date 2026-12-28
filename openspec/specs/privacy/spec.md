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
