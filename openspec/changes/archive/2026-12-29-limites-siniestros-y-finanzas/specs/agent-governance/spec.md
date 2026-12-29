## ADDED Requirements

### Requirement: Pausar exige Autorización en el área

Fuera de Gobierno IA, solo DEBE (SHALL) pausar un agente quien tenga el rol y una Autorización mayor que 0 en el área de ese agente.

#### Scenario: Finanzas sin límite en primas

- **GIVEN** Sergio, de Finanzas, con límite en pagos y 0 en primas
- **WHEN** intenta pausar el agente de primas
- **THEN** se responde 403, y David, que sí tiene límite en primas, puede pausarlo

Prueba: `backend/tests/test_authority.py::test_pausing_an_agent_needs_authority_in_its_area`
