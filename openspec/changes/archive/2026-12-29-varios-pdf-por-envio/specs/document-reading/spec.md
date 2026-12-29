## ADDED Requirements

### Requirement: Tipo de cada documento del envío

El código DEBE (SHALL) clasificar cada documento como solicitud, documento médico, informe, factura, sin datos u otro, sin IA. Un documento Sin datos,
como un logotipo o unas condiciones generales, DEBE (SHALL) guardarse y poder verse, y NO DEBE (SHALL NOT) enviarse al Agente de extracción.

#### Scenario: Documentos de apoyo

- **GIVEN** un cuestionario médico, un informe, una factura y unas condiciones generales
- **WHEN** se clasifican
- **THEN** cada uno recibe su tipo

Prueba: `backend/tests/test_envelopes.py::test_supporting_documents_are_told_apart`

#### Scenario: Logotipo

- **GIVEN** una imagen sin texto
- **WHEN** se clasifica
- **THEN** se guarda como una página sin datos

Prueba: `backend/tests/test_envelopes.py::test_a_logo_is_kept_as_a_page_without_data`

#### Scenario: Sin datos

- **GIVEN** una solicitud con sus condiciones generales
- **WHEN** se procesa
- **THEN** las condiciones constan en el Expediente y no cambian la decisión

Prueba: `backend/tests/test_envelopes.py::test_a_document_without_data_changes_nothing`

### Requirement: Datos de todos los documentos

El sistema DEBE (SHALL) buscar los datos en todos los documentos del Envío y juntarlos con las reglas de la Respuesta del bróker: rellenar lo que falta
y, si uno contradice un dato fiable, enseñar los dos y esperar a que una persona elija. Cada dato DEBE (SHALL) decir de qué documento sale.

#### Scenario: El dato está en otro PDF

- **GIVEN** una solicitud de Life sin el índice de masa corporal y un cuestionario médico que lo trae
- **WHEN** se procesa
- **THEN** el dato entra con el documento, la página y la cita, y lo confirma una persona

Prueba: `backend/tests/test_envelopes.py::test_the_medical_form_fills_what_the_application_leaves_blank`

#### Scenario: No se pide lo que ya ha llegado

- **GIVEN** un dato que falta en la solicitud y está en otro documento
- **WHEN** se decide qué pedir al bróker
- **THEN** ese dato no se pide

Prueba: `backend/tests/test_envelopes.py::test_the_broker_is_not_asked_for_what_came_in_another_document`

#### Scenario: En el portal

- **GIVEN** un Expediente con varios documentos
- **WHEN** se abre
- **THEN** se ve la lista con lo que aporta cada uno

Prueba: `e2e/portal.mjs`
