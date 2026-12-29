## MODIFIED Requirements

### Requirement: Solo suscripción sénior cambia el producto

El sistema DEBE (SHALL) exigir el rol de suscripción sénior y Autorización en el ramo para crear, evaluar y promocionar una versión, y anotar
cada paso en el registro de auditoría.

#### Scenario: Otro rol

- **GIVEN** la sesión de Ana o la de Alex
- **WHEN** intentan crear un borrador
- **THEN** se responde 403

Prueba: `backend/tests/test_product.py::test_only_senior_underwriting_changes_the_product`

#### Scenario: Sénior sin autorización en el ramo

- **GIVEN** la sesión de Carlos, con límite 0 en Life
- **WHEN** intenta crear un borrador de Life
- **THEN** se responde 403

Prueba: `backend/tests/test_product.py::test_only_senior_underwriting_changes_the_product`

## ADDED Requirements

### Requirement: Responsable de cada tarifa

Cada Versión de producto activa DEBE (SHALL) tener un Responsable de las reglas: la persona que la promocionó.

#### Scenario: Promoción

- **GIVEN** una versión evaluada
- **WHEN** otra persona la promociona
- **THEN** esa persona consta como su responsable

Prueba: `backend/tests/test_model_lifecycle.py`
