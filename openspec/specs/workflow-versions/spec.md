# Especificación: Versiones de workflow

**Personas:** [Gobierno IA](../../../docs/personas.md#ai_governance), [Operación de la plataforma](../../../docs/personas.md#operator)

## Purpose

Cambiar el código de un workflow sin romper los Expedientes abiertos, que pueden esperar días a una persona o a unos fondos.

## Requirements

### Requirement: Versión fija por Expediente

Cada Expediente con workflow DEBE (SHALL) tener una Versión de workflow entera, fijada en su primera tarea y
conservada hasta que se cierra. Los Expedientes nuevos toman la versión actual.

#### Scenario: Expediente nuevo

- **GIVEN** la versión actual es la 2
- **WHEN** arranca un Expediente, también el pago de un siniestro
- **THEN** queda en la versión 2, con el search attribute `WorkflowVersion` y la versión anotada en el Expediente

Prueba: `backend/tests/test_versions.py::test_new_case_gets_the_current_version`

#### Scenario: Continue-As-New

- **GIVEN** una conciliación de la versión 2 esperando fondos
- **WHEN** la ejecución continúa como nueva
- **THEN** la ejecución siguiente sigue en la versión 2

Prueba: `backend/tests/test_versions.py::test_version_survives_continue_as_new`

### Requirement: Las ejecuciones abiertas sobreviven a un cambio

El código de workflow DEBE (SHALL) repetir sin divergencias los historiales de todas las versiones admitidas. La
versión 1 no tiene marca en su historial y conserva sus comandos.

#### Scenario: Historiales grabados

- **GIVEN** historiales reales de la versión 1 y de la versión 2, incluidos Expedientes que esperan a una persona o fondos
- **WHEN** se repiten con el código actual
- **THEN** ninguno diverge

Prueba: `backend/tests/test_versions.py::test_recorded_histories_replay`

#### Scenario: Cobertura de los historiales

- **GIVEN** las seis clases de workflow
- **WHEN** se revisan los historiales de la versión 1
- **THEN** hay al menos uno de cada clase y uno abierto de cada clase

Prueba: `backend/tests/test_versions.py::test_histories_cover_every_workflow`

#### Scenario: Cambio sin versión

- **GIVEN** un historial de la versión 1
- **WHEN** se repite con un código que añade un comando sin comprobar la versión
- **THEN** el replay falla

Prueba: `backend/tests/test_versions.py::test_a_change_without_a_version_breaks_replay`

### Requirement: Continuaciones anteriores a las versiones

Una ejecución continuada que no trae versión en su entrada DEBE (SHALL) ser de la versión 1, aunque su primera
tarea la procese el código nuevo.

#### Scenario: Continuada por el código anterior

- **GIVEN** una ejecución creada por `continue_as_new` sin versión en su entrada
- **WHEN** arranca con el código actual
- **THEN** se comporta como la versión 1: sin search attribute `WorkflowVersion`

Prueba: `backend/tests/test_versions.py::test_a_continued_run_keeps_version_1`

### Requirement: Versión visible

La plataforma DEBE (SHALL) mostrar la versión de cada Expediente y, por versión, qué cambió, si es la actual y
cuántos Expedientes abiertos le quedan.

#### Scenario: Saber si una versión se puede retirar

- **GIVEN** Expedientes abiertos de las versiones 1 y 2
- **WHEN** se consulta `./seguros versiones`
- **THEN** cada versión aparece con su recuento, y la actual marcada

Prueba: `backend/tests/test_versions.py::test_open_cases_by_version`

#### Scenario: Expedientes sin workflow

- **GIVEN** un Expediente del histórico sembrado, o uno cuyo workflow todavía no ha arrancado
- **WHEN** se consulta su versión
- **THEN** no tiene ninguna, en vez de presentarse como versión 1

Prueba: `backend/tests/test_versions.py::test_cases_without_workflow_have_no_version`

### Requirement: Actualización sin borrar datos

Una instalación arrancada DEBE (SHALL) actualizarse con `make up`: el bootstrap registra el search attribute que
falte y la base de datos admite las filas que ya existían.

#### Scenario: Search attribute nuevo

- **GIVEN** un clúster creado por una versión anterior
- **WHEN** se ejecuta el bootstrap
- **THEN** registra `WorkflowVersion` como entero en los namespaces que no lo tengan

Prueba: `backend/tests/test_versions.py::test_bootstrap_registers_the_version_attribute`
