## REMOVED Requirements

### Requirement: Condiciones del Registro de producto

**Reason**: las condiciones salen del Paquete de reglas.
**Migration**: «Condiciones de la Compañía».

## ADDED Requirements

### Requirement: Condiciones de la Compañía

El workflow DEBE (SHALL) calcular la prima y emitir la póliza con la fórmula, las coberturas y la Franquicia de la Versión de reglas
fijada al empezar.

#### Scenario: Emisión con las reglas en vigor

- **GIVEN** unas reglas de Property con otra Franquicia y otras coberturas
- **WHEN** se aprueba una solicitud
- **THEN** el PAS recibe esas coberturas, esa Franquicia y el número de versión

Prueba: `backend/tests/test_product.py::test_policy_is_issued_with_the_active_rules`
