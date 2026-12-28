# Especificación: Suplementos

## Purpose

Aplicar cambios a una póliza vigente: comparar lo pedido con lo contratado, calcular la variación de prima y decidir si basta el Motor de reglas.

## Requirements

### Requirement: Solo cambios reales

El sistema DEBE (SHALL) enviar al PAS únicamente los campos que difieren de la póliza vigente, con la variación de prima.

#### Scenario: Suma y cobertura nuevas

- **GIVEN** un Suplemento que sube la suma y añade Robo
- **WHEN** se aprueba solo
- **THEN** el PAS recibe esos dos cambios, una variación positiva y el Expediente queda en `PENDING_SIGNATURE`

Prueba: `backend/tests/test_workflows.py::test_endorsement_sends_only_real_changes`

### Requirement: Póliza vigente obligatoria

Un Suplemento sobre una póliza inexistente o no vigente DEBE (SHALL) rechazarse.

#### Scenario: Sin póliza en vigor

- **GIVEN** una póliza que no existe o que no está firmada y vigente
- **WHEN** se evalúa
- **THEN** la decisión es rechazo automático

Prueba: `backend/tests/test_rules.py::test_endorsement_routes`

### Requirement: Límite de aumento

Un aumento de suma asegurada superior al 25 % o la ausencia de cambios DEBE (SHALL) llevar el Suplemento a la Cola humana.

#### Scenario: En el límite

- **GIVEN** una póliza de 1.000.000 EUR
- **WHEN** se pide 1.250.000 o 1.250.001 EUR
- **THEN** el primero se aprueba y el segundo se revisa

Prueba: `backend/tests/test_rules.py::test_endorsement_routes`

#### Scenario: Aumento del 90 %

- **GIVEN** un Suplemento con aumento del 90 %
- **WHEN** la suscriptora lo rechaza
- **THEN** queda en `REJECTED`

Prueba: `scripts/run_demo.py`

### Requirement: Firma externa

El PAS DEBE (SHALL) aplicar los cambios de un Suplemento a la póliza solo cuando se firma.

#### Scenario: Firma simulada

- **GIVEN** un Suplemento en `PENDING_SIGNATURE`
- **WHEN** se firma desde el simulador
- **THEN** la suma asegurada de la póliza aumenta

Prueba: `scripts/run_demo.py`
