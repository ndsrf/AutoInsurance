## ADDED Requirements

### Requirement: Dos pasos de IA

Lo que se lee con IA DEBE (SHALL) pasar por dos pasos: la Ingesta localiza el fragmento literal de cada dato y la Interpretación dice
qué vale. Cada paso DEBE (SHALL) usar su propia versión, y la Lectura DEBE (SHALL) decir con cuál se hizo cada uno.

#### Scenario: Un modelo para cada paso

- **GIVEN** una Ingesta y una Interpretación con modelos distintos
- **WHEN** se lee un documento
- **THEN** cada llamada usa el suyo y la Lectura nombra las dos versiones

Prueba: `backend/tests/test_steps.py::test_each_step_uses_its_own_model`

#### Scenario: Lo que ve el segundo paso

- **GIVEN** un documento con más texto del necesario
- **WHEN** se interpreta
- **THEN** la Interpretación recibe solo los fragmentos localizados

Prueba: `backend/tests/test_steps.py::test_the_second_step_only_sees_the_passages`

#### Scenario: Fragmento inventado

- **GIVEN** una Ingesta que devuelve un fragmento que no está en la página
- **WHEN** se comprueba
- **THEN** se descarta y no llega a la Interpretación

Prueba: `backend/tests/test_steps.py::test_an_invented_passage_does_not_reach_the_second_step`

#### Scenario: Mismo resultado

- **GIVEN** los documentos de ejemplo de cada tipo y formato
- **WHEN** se leen en un paso y en dos
- **THEN** los datos y sus citas son los mismos

Prueba: `backend/tests/test_steps.py::test_two_steps_read_the_same_as_one`

### Requirement: Golden Dataset de lectura

El repositorio DEBE (SHALL) llevar documentos y correos con los datos que hay que sacar de cada uno, en seis formatos: conocido,
cambiado, logo y tabla, carta, escaneado y correo sin PDF. `make eval` DEBE (SHALL) fallar por debajo del 95 % de los datos, con un
valor falso o si no se reconoce el tipo o el formato.

#### Scenario: Todos los formatos

- **GIVEN** el Golden Dataset de lectura
- **WHEN** se recorre
- **THEN** hay casos de los seis formatos y de todos los tipos de documento

Prueba: `backend/tests/test_steps.py::test_the_reading_dataset_covers_every_way_a_request_arrives`

#### Scenario: La configuración inicial lo supera

- **GIVEN** las versiones con las que arranca la plataforma
- **WHEN** se evalúa la lectura
- **THEN** el resultado es apto

Prueba: `backend/tests/test_steps.py::test_the_reading_dataset_passes`
