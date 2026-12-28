## MODIFIED Requirements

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
