## ADDED Requirements

### Requirement: Peticiones y respuestas en el historial

El Historial DEBE (SHALL) distinguir una petición automática, una enviada por una persona y la respuesta del bróker, que es de un tercero.

#### Scenario: Quién preguntó y quién contestó

- **GIVEN** un Expediente con una petición automática y su respuesta
- **WHEN** se consulta el Historial
- **THEN** la petición figura como automática y la respuesta como del bróker

Prueba: `backend/tests/test_requests.py::test_history_tells_who_asked_and_who_answered`
