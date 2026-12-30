## ADDED Requirements

### Requirement: Criterios de renovación de la Compañía

El Paquete de reglas DEBE (SHALL) admitir una sección opcional `renovaciones/` con el plazo de búsqueda, la variación de prima automática y los criterios para cambiar condiciones, no renovar o pedir una revisión.

#### Scenario: Se guarda y se exporta

- **GIVEN** el paquete de cada Compañía
- **WHEN** se exporta y se vuelve a leer
- **THEN** la sección no cambia

Prueba: `backend/tests/test_rulebook.py::test_a_package_survives_the_round_trip`

#### Scenario: Casos de la Compañía

- **GIVEN** los casos de `renovaciones/casos.yaml`
- **WHEN** se comprueban
- **THEN** cada uno da el resultado escrito

Prueba: `backend/tests/test_rulebook.py::test_each_company_passes_its_own_cases`

#### Scenario: Sin la sección

- **GIVEN** un paquete sin `renovaciones/`
- **WHEN** se buscan vencimientos
- **THEN** no se abre ninguno

Prueba: `backend/tests/test_renewals.py::test_the_company_says_when_to_look`
