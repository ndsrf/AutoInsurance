## ADDED Requirements

### Requirement: Herramientas de la Compañía

Una Compañía DEBE (SHALL) poder añadir una Consulta que contesta un servicio suyo, sin cambiar el código del producto. Su fichero dice a qué dirección se llama, qué se envía y qué contesta. Lo que contesta es un dato más
para los criterios y la prima: una Herramienta NO DEBE (SHALL NOT) decidir nada.

#### Scenario: La plantilla

- **GIVEN** la carpeta `herramientas/catastro`, que se copia para hacer otra
- **WHEN** se compara con la que usa la Compañía A
- **THEN** es la misma, y sustituye a la Consulta del producto con ese id

Prueba: `backend/tests/test_tools.py::test_the_template_is_the_one_the_demo_company_uses`

#### Scenario: Un Ramo la usa

- **GIVEN** Property, que consulta Catastro
- **WHEN** entra una solicitud
- **THEN** se pregunta a la Herramienta y su respuesta llega a las reglas

Prueba: `backend/tests/test_tools.py::test_a_tool_feeds_the_rules_of_its_line`

#### Scenario: Un fichero mal escrito

- **GIVEN** una dirección sin https, una contraseña dentro, un texto libre como respuesta o un ejemplo que no encaja
- **WHEN** se comprueba
- **THEN** se rechaza y se dice qué corregir

Prueba: `backend/tests/test_tools.py::test_a_wrong_file_says_what_to_correct`

#### Scenario: Dos fuentes para el mismo dato

- **GIVEN** dos Herramientas que aportan el mismo dato a un Ramo
- **WHEN** se comprueban las reglas
- **THEN** se rechazan

Prueba: `backend/tests/test_tools.py::test_a_tool_cannot_give_a_fact_that_the_line_already_has`

### Requirement: Una Herramienta solo recibe y aporta lo declarado

La plataforma DEBE (SHALL) enviar solo lo que declara el fichero, y solo a un servidor autorizado en la instalación. De la respuesta DEBE (SHALL) usar solo lo declarado, con su tipo comprobado. La contraseña
NO DEBE (SHALL NOT) estar en las reglas.

#### Scenario: Lo que entra y lo que sale

- **GIVEN** un servicio que contesta datos de más
- **WHEN** se le pregunta
- **THEN** recibe solo lo declarado, y lo que sobra se descarta

Prueba: `backend/tests/test_tools.py::test_only_what_is_declared_goes_out_and_comes_in`

#### Scenario: Un servidor sin autorizar

- **GIVEN** unas reglas aprobadas con una dirección que no está en `TOOL_HOSTS`
- **WHEN** toca preguntar
- **THEN** no se le envía nada

Prueba: `backend/tests/test_tools.py::test_only_authorised_servers_are_called`

#### Scenario: Una respuesta que no cumple

- **GIVEN** un servicio que contesta con otro tipo, con demasiados datos, con un error o con una redirección
- **WHEN** se le pregunta
- **THEN** no vale como respuesta, y el error no lleva ni lo enviado ni la contraseña

Prueba: `backend/tests/test_tools.py::test_an_answer_that_breaks_the_contract_is_no_answer`

### Requirement: Sin una respuesta válida decide una persona

Si una Herramienta no contesta bien, el Expediente DEBE (SHALL) verlo una persona, digan lo que digan las reglas. Si contesta que no le consta, se hace lo que dice `si_no_consta`.

#### Scenario: El servicio no funciona

- **GIVEN** una Herramienta que falla
- **WHEN** se agotan los reintentos
- **THEN** el Expediente no se detiene ni se aprueba solo: lo ve una persona, con ese motivo

Prueba: `backend/tests/test_tools.py::test_a_broken_tool_does_not_stop_the_case`

#### Scenario: No le consta

- **GIVEN** una dirección que no está en Catastro, con `si_no_consta: seguir`
- **WHEN** se decide
- **THEN** no es una duda; con un fallo sí lo sería

Prueba: `backend/tests/test_tools.py::test_a_tool_that_failed_always_needs_a_person`

### Requirement: Un comando dice si una Herramienta está bien hecha

`./seguros herramientas comprobar` DEBE (SHALL) llamar al servicio con los ejemplos del fichero y decir qué falla en cada uno.

#### Scenario: Un ejemplo que no coincide

- **GIVEN** un servicio que contesta otro año, o al que le falta la contraseña
- **WHEN** se comprueba
- **THEN** se dice qué ha contestado y qué se esperaba, o qué variable falta

Prueba: `backend/tests/test_tools.py::test_the_probe_says_what_is_wrong`

#### Scenario: Un servicio abierto a cualquiera

- **GIVEN** un servicio que dice pedir contraseña y contesta sin ella
- **WHEN** se comprueba
- **THEN** no pasa la comprobación

Prueba: `backend/tests/test_tools.py::test_the_probe_catches_a_service_that_ignores_the_key`
