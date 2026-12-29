# Delta: Reglas de la Compañía

## ADDED Requirements

### Requirement: Las reglas con un formato anterior siguen valiendo

El sistema DEBE (SHALL) leer las Versiones de reglas y los ficheros escritos con un formato anterior sin cambiar lo guardado, y DEBE (SHALL) decidir y cobrar con ellos
lo mismo que antes.

#### Scenario: Una versión guardada

- **GIVEN** unas reglas aprobadas cuando Property y Life iban aparte
- **WHEN** se leen
- **THEN** dicen lo mismo que las de ahora, salvo los casos de prueba añadidos

Prueba: `backend/tests/test_old_rules.py::test_the_old_rules_say_the_same_as_the_new_ones`

#### Scenario: Lo aprobado no se toca

- **GIVEN** esa misma versión
- **WHEN** se usa
- **THEN** su contenido y su huella no cambian

Prueba: `backend/tests/test_old_rules.py::test_a_published_version_is_read_without_touching_it`

#### Scenario: Ficheros antiguos

- **GIVEN** una exportación con las carpetas `property/` y `life/`
- **WHEN** se importa
- **THEN** se admite como Ramos

Prueba: `backend/tests/test_old_rules.py::test_old_files_can_still_be_imported`

#### Scenario: Un criterio que ya regía sin caso

- **GIVEN** un criterio en vigor que ningún caso prueba
- **WHEN** se evalúa un borrador que no lo toca, y otro que lo cambia
- **THEN** solo el segundo necesita su caso

Prueba: `backend/tests/test_old_rules.py::test_a_rule_already_in_force_without_a_case_does_not_block_other_changes`
