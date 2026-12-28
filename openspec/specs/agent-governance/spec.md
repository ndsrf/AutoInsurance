# Especificación: Gobierno de agentes

## Purpose

Controlar qué puede decidir cada agente: pausa, presupuesto, proveedor y promoción de versiones.

## Requirements

### Requirement: Kill Switch

Con el Kill Switch de un agente activado, los casos que serían automáticos DEBEN (SHALL) pasar a la Cola humana.

#### Scenario: Property en pausa

- **GIVEN** el Kill Switch de Property activado
- **WHEN** llega una solicitud aprobable
- **THEN** queda en la cola y no se crea póliza

Prueba: `backend/tests/test_workflows.py::test_kill_switch_sends_automatic_cases_to_people`

### Requirement: Fallo del agente

Si el Agente de extracción no puede trabajar, el Expediente DEBE (SHALL) quedar en la Cola humana y no aprobarse mientras falten datos críticos.

#### Scenario: Pausa, presupuesto o caída

- **GIVEN** la extracción falla por Kill Switch, tokens u otro error
- **WHEN** el workflow sigue
- **THEN** va a la cola, rechaza la aprobación y tras introducir los datos a mano recalcula y permite aprobar

Prueba: `backend/tests/test_workflows.py::test_agent_failure_leaves_a_manual_case`

### Requirement: Presupuesto de tokens

Antes de cada llamada al modelo, el sistema DEBE (SHALL) poder vetarla con la estimación de tokens.

#### Scenario: Veto

- **GIVEN** una reserva que no admite el gasto
- **WHEN** se pide una extracción
- **THEN** la llamada no se hace

Prueba: `backend/tests/test_agent.py::test_budget_can_veto_the_call`

### Requirement: Proveedor de respaldo

En modo real, si el proveedor principal falla, el sistema DEBE (SHALL) probar el de respaldo, y sin claves DEBE (SHALL) fallar con un error claro.

#### Scenario: Principal caído

- **GIVEN** dos claves configuradas
- **WHEN** el principal falla
- **THEN** responde el de respaldo

Prueba: `backend/tests/test_agent.py::test_provider_fallback`

#### Scenario: Sin claves

- **GIVEN** `MOCK_LLM=false` y ninguna clave
- **WHEN** se pide una extracción
- **THEN** falla indicando que no hay API key

Prueba: `backend/tests/test_agent.py::test_real_mode_without_keys_fails_clearly`

### Requirement: Puerta del Golden Dataset

Una versión que no supere el Golden Dataset (95 % de campos, 90 % de decisiones y ninguna aprobación indebida) DEBE (SHALL) quedar bloqueada para promoción.

#### Scenario: Umbrales relajados

- **GIVEN** umbrales de Property rebajados
- **WHEN** se evalúan los 11 casos
- **THEN** no supera la evaluación por aprobar sin revisión los casos G02 y G11

Prueba: `backend/tests/test_agent.py::test_golden_dataset_passes_and_blocks_unsafe_thresholds`

#### Scenario: Solo baja la confianza mínima

- **GIVEN** un borrador de Property con la confianza mínima a 0 y el resto de umbrales intactos
- **WHEN** se evalúan los 11 casos
- **THEN** no supera la evaluación por aprobar sin revisión el caso G11

Prueba: `backend/tests/test_agent.py::test_golden_dataset_blocks_lowering_only_the_confidence`

#### Scenario: Promoción bloqueada

- **GIVEN** un borrador que no ha superado la evaluación
- **WHEN** se intenta promocionar
- **THEN** se responde 409

Prueba: `scripts/run_demo.py`

### Requirement: Sin casos propios no hay promoción

Una versión de un agente sin casos en el Golden Dataset NO DEBE (SHALL NOT) superar la evaluación.

#### Scenario: Borrador de Suplementos

- **GIVEN** un borrador de `endorsement-agent`, que no tiene casos
- **WHEN** se evalúa
- **THEN** la evaluación no se supera y explica el motivo

Prueba: `scripts/run_demo.py`
