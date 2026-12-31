## ADDED Requirements

### Requirement: Cambios que el bróker puede pedir

Cada Ramo DEBE (SHALL) poder decir cuántos días se mueve la fecha de efecto, si se cambia la forma de pago y qué coberturas se quitan o se añaden, con su efecto en la prima. Unas reglas sin esta lista no admiten ninguno.

#### Scenario: Una lista sin sentido

- **GIVEN** unas reglas que dejan quitar todas las coberturas, o que bajan la prima al añadir una
- **WHEN** se comprueban
- **THEN** se rechazan y se dice por qué

Prueba: `backend/tests/test_offer_changes.py::test_changes_that_make_no_sense_are_rejected`

#### Scenario: Reglas sin la lista

- **GIVEN** un Paquete de reglas guardado antes
- **WHEN** se lee y se vuelve a guardar
- **THEN** conserva su huella y no admite cambios

Prueba: `backend/tests/test_offer_changes.py::test_a_package_without_the_list_keeps_its_digest`

