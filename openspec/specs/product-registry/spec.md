# Especificación: Registro de producto

## Purpose

Cambiar tarifas, coberturas y Franquicia de Property y Life sin tocar código, y saber siempre con qué versión se calculó una póliza.

## Requirements

### Requirement: Versiones que no se editan

El Registro de producto DEBE (SHALL) guardar por ramo versiones con tasas, factores, coberturas y Franquicia. Un cambio
crea un borrador con el número siguiente y deja intactas las demás versiones.

#### Scenario: Borrador nuevo

- **GIVEN** la versión `v1` de Property activa
- **WHEN** Carlos crea un borrador con otra Franquicia
- **THEN** nace `v2` en borrador y `v1` sigue activa con sus valores

Prueba: `scripts/run_demo.py`

#### Scenario: Los valores iniciales son los de antes

- **GIVEN** la versión `v1` de cada ramo
- **WHEN** se calcula la prima de un riesgo de Property y otro de Life
- **THEN** coincide al céntimo con la que daba el código anterior al registro

Prueba: `backend/tests/test_product.py::test_v1_keeps_the_prices_it_replaces`

### Requirement: Contenido válido

El sistema DEBE (SHALL) rechazar un producto con factores que no sean los del ramo, valores negativos o no finitos,
actividades repetidas o coberturas que el Motor de reglas de siniestros no reconoce.

#### Scenario: Borrador mal formado

- **GIVEN** un factor a 0, un factor desconocido o que falta, una tasa negativa, una actividad repetida, una cobertura inventada o ninguna
- **WHEN** se valida
- **THEN** se rechaza

Prueba: `backend/tests/test_product.py::test_invalid_products_are_rejected`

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

### Requirement: Evaluación antes de promocionar

Un borrador DEBE (SHALL) superar los casos del Golden Dataset de su ramo para promocionarse: 90 % de decisiones y
ninguna aprobación indebida. La evaluación muestra la prima de cada caso con la versión activa y con el borrador.

#### Scenario: Cambio de precio

- **GIVEN** un borrador que sube un 10 % la tasa de oficinas
- **WHEN** se evalúa
- **THEN** la supera y enseña la prima anterior y la nueva de cada caso

Prueba: `backend/tests/test_product.py::test_evaluation_shows_the_price_change`

#### Scenario: Tarifa que rompe las decisiones

- **GIVEN** un borrador con la tasa de oficinas multiplicada por cien
- **WHEN** se evalúa
- **THEN** no la supera, porque un caso que se aprobaba solo pasa a revisión

Prueba: `backend/tests/test_product.py::test_evaluation_blocks_a_broken_tariff`

#### Scenario: Promoción bloqueada

- **GIVEN** un borrador sin evaluar, o evaluado contra una versión que ya no es la activa
- **WHEN** se intenta promocionar
- **THEN** se rechaza y se pide evaluarlo de nuevo

Prueba: `backend/tests/test_product.py::test_promotion_needs_a_current_evaluation`

### Requirement: Una póliza conserva su versión

La póliza DEBE (SHALL) guardar la versión con la que se calculó, y promocionar otra NO DEBE (SHALL NOT) cambiarla.

#### Scenario: Promoción con un Expediente abierto

- **GIVEN** un Expediente en la Cola humana que empezó con `v1`
- **WHEN** se promociona `v2` y después se corrige y aprueba el Expediente
- **THEN** la póliza se emite con las condiciones de `v1`, y la siguiente solicitud usa `v2`

Prueba: `backend/tests/test_product.py::test_an_open_case_keeps_its_product_version`

### Requirement: Los casos guardados también evalúan el producto

La evaluación de un borrador de producto DEBE (SHALL) incluir los casos guardados de su ramo y repetirse si se guarda otro
después.

#### Scenario: Tarifa con un caso guardado que se aprueba solo

- **GIVEN** un caso guardado de Property que debía ver una persona
- **WHEN** se evalúa un borrador con el que se aprueba solo
- **THEN** no se supera

Prueba: `backend/tests/test_golden.py::test_a_saved_case_blocks_a_draft_that_approves_it`

### Requirement: Dos personas para promocionar una tarifa

El sistema DEBE (SHALL) exigir que promocione una Versión de producto alguien distinto de quien la creó.

#### Scenario: Quien crea intenta promocionar

- **GIVEN** una versión evaluada
- **WHEN** la promociona quien la creó
- **THEN** se rechaza

Prueba: `backend/tests/test_model_lifecycle.py`

### Requirement: Responsable de cada tarifa

Cada Versión de producto activa DEBE (SHALL) tener un Responsable de las reglas: la persona que la promocionó.

#### Scenario: Promoción

- **GIVEN** una versión evaluada
- **WHEN** otra persona la promociona
- **THEN** esa persona consta como su responsable

Prueba: `backend/tests/test_model_lifecycle.py`
