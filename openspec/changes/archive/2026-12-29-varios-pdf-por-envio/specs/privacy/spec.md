## ADDED Requirements

### Requirement: Documentos de otra área en un envío

Cuando un Envío trae documentos de varias áreas, cada persona DEBE (SHALL) ver y abrir solo los de los tipos de su rol. Del resto solo sabe
cuántos son.

#### Scenario: Cuestionario médico

- **GIVEN** un envío con un cuestionario médico y un parte de siniestro
- **WHEN** lo abre una tramitadora de siniestros
- **THEN** no ve el cuestionario ni puede descargarlo, repartirlo o descartarlo

Prueba: `backend/tests/test_envelopes.py::test_each_area_only_opens_its_documents`
