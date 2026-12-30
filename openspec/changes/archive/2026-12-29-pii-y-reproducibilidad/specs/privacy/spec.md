## ADDED Requirements

### Requirement: Nombres y direcciones sin rótulo

El sistema DEBE (SHALL) reconocer en local nombres, direcciones y razones sociales que no lleven rótulo y ocultarlos antes de llamar al modelo.

#### Scenario: Texto sin rótulos

- **GIVEN** una carta que nombra a una persona y su calle
- **WHEN** se envía al modelo
- **THEN** no aparecen ni el nombre ni la calle

Prueba: `backend/tests/test_pii.py::test_personal_data_without_a_label_stays_at_home`

### Requirement: Datos del Expediente cifrados

El sistema DEBE (SHALL) guardar cifrados en PostgreSQL los datos de cada Expediente.

#### Scenario: Consulta directa a la base de datos

- **GIVEN** un Expediente con antecedentes médicos
- **WHEN** se lee la fila
- **THEN** el dato no está en claro

Prueba: `backend/tests/test_health_data.py::test_case_data_is_stored_encrypted_and_still_filterable_by_format`

### Requirement: Datos de salud solo a proveedores autorizados

El sistema DEBE (SHALL) enviar datos de salud solo a los proveedores autorizados en `HEALTH_PROVIDERS` o a uno local, también como respaldo.

#### Scenario: Respaldo no autorizado

- **GIVEN** una solicitud de Life y un respaldo sin autorizar
- **WHEN** falla el principal
- **THEN** el dato no sale hacia el respaldo

Prueba: `backend/tests/test_health_data.py::test_health_data_only_reaches_authorised_providers`
