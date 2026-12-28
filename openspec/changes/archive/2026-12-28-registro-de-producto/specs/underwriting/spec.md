## ADDED Requirements

### Requirement: Condiciones del Registro de producto

El workflow DEBE (SHALL) calcular la prima y emitir la póliza con las tasas, coberturas y Franquicia de la versión de
producto fijada al empezar.

#### Scenario: Emisión con la versión activa

- **GIVEN** una versión de Property con otra Franquicia y otras coberturas
- **WHEN** se aprueba una solicitud
- **THEN** el PAS recibe esas coberturas, esa Franquicia y el número de versión

Prueba: `backend/tests/test_product.py::test_policy_is_issued_with_the_active_product`

### Requirement: Sin datos no hay prima

Si falta un dato que la tarifa necesita, el sistema NO DEBE (SHALL NOT) suponerlo: deja la prima sin calcular y el
Expediente en la Cola humana hasta que una persona lo introduce.

#### Scenario: Falta saber si fuma

- **GIVEN** una solicitud de Life sin el dato de fumador
- **WHEN** se evalúa
- **THEN** no hay prima, no se consulta la tabla actuarial y no se puede aprobar; al introducirlo se calcula y se puede aprobar

Prueba: `backend/tests/test_product.py::test_a_missing_smoker_answer_is_asked_for`
