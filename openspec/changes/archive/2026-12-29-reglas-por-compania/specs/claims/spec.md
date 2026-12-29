## ADDED Requirements

### Requirement: Criterios de siniestros de la Compañía

El siniestro DEBE (SHALL) decidirse con el límite y los criterios de la Versión de reglas fijada al abrirlo.

#### Scenario: Otro límite

- **GIVEN** unas reglas con un límite automático de 100 EUR
- **WHEN** llega un siniestro que antes se aprobaba solo
- **THEN** espera a una persona, y siniestros sénior puede pasarlo a las reglas en vigor

Prueba: `backend/tests/test_company_rules.py::test_a_claim_follows_the_rules_of_the_company`
