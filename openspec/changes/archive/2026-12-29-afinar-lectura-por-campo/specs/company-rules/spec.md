## ADDED Requirements

### Requirement: Cada campo dice cómo se lee

Los campos de un Ramo y su importe asegurado DEBEN (SHALL) admitir Indicaciones de lectura: cómo leerlo, con qué otros nombres aparece, con qué no confundirlo y un
ejemplo. Son parte de la Versión de reglas y solo valen en ese Ramo.

#### Scenario: Se escriben con las demás reglas

- **GIVEN** un campo con indicaciones
- **WHEN** se exporta el paquete y se vuelve a importar
- **THEN** dice lo mismo, y unas reglas sin indicaciones conservan la huella que tenían

Prueba: `backend/tests/test_reading_hints.py::test_hints_are_written_in_files_and_only_change_the_fingerprint_when_used`

#### Scenario: Indicaciones que confunden

- **GIVEN** un nombre que ya es de otro campo, o que está a la vez en «también aparece como» y en «no confundir con»
- **WHEN** se comprueba el paquete
- **THEN** se rechaza y se explica el fallo

Prueba: `backend/tests/test_reading_hints.py::test_hints_that_would_mislead_are_rejected`

### Requirement: Las indicaciones pasan por los Golden Datasets

Un borrador que cambia Indicaciones de lectura DEBE (SHALL) evaluarse con los Golden Datasets de lectura y de decisión, con las indicaciones nuevas y con las que
rigen. NO DEBE (SHALL NOT) aprobarse si lee peor en algún formato, si da un valor que no está o si hay algo escrito que la evaluación no ha podido probar.

#### Scenario: Qué se mide

- **GIVEN** un borrador que cambia las indicaciones de un campo de Ciber
- **WHEN** se evalúa
- **THEN** se leen los casos de Ciber con ellas y sin ellas, y consta cuántos traen ese dato y con qué versiones se ha leído

Prueba: `backend/tests/test_reading_hints.py::test_new_hints_go_through_the_golden_datasets`

#### Scenario: Lee peor

- **GIVEN** una indicación que hace perder un dato que antes se leía
- **WHEN** se evalúa
- **THEN** no la supera, y dice en qué formato y en qué campo

Prueba: `backend/tests/test_reading_hints.py::test_hints_that_read_worse_are_not_approved`

#### Scenario: El lector simulado

- **GIVEN** una explicación, un ejemplo o un «no confundir con», y el lector simulado, que no los lee
- **WHEN** se intenta aprobar
- **THEN** se rechaza y se pide evaluar con un modelo real

Prueba: `backend/tests/test_reading_hints.py::test_what_the_simulated_reader_ignores_is_not_taken_as_proven`

#### Scenario: Ningún caso trae el dato

- **GIVEN** indicaciones en un campo que no está en ningún caso
- **WHEN** se evalúa
- **THEN** no la supera y dice qué campo no ha probado nadie

Prueba: `backend/tests/test_reading_hints.py::test_a_field_without_cases_is_not_approved`

#### Scenario: Cambia quien lee

- **GIVEN** un borrador evaluado
- **WHEN** se promociona otra versión de la Ingesta y después se intenta aprobar
- **THEN** se pide evaluarlo de nuevo

Prueba: `backend/tests/test_reading_hints.py::test_another_reader_needs_another_evaluation`

### Requirement: Probar la lectura antes de guardar

Quien escribe reglas DEBE (SHALL) poder leer un PDF con lo que está escribiendo y ver el valor de cada campo, su cita y lo que se leía con las indicaciones en vigor. NO
DEBE (SHALL NOT) guardarse el documento ni las reglas.

#### Scenario: Antes y después

- **GIVEN** una indicación a medio escribir y un PDF
- **WHEN** se prueba la lectura
- **THEN** se ve qué cambia en cada campo y qué parte no tiene en cuenta el lector simulado, y no se guarda nada

Prueba: `backend/tests/test_reading_hints.py::test_a_reading_can_be_tried_before_saving_it`

#### Scenario: En el portal

- **GIVEN** Carlos en el editor de Ciber
- **WHEN** escribe otro nombre para la facturación y prueba un PDF que la llama así
- **THEN** ve el dato que antes no se encontraba

Prueba: `e2e/portal.mjs`
