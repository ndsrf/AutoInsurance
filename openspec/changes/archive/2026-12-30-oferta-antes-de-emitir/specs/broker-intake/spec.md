## MODIFIED Requirements

### Requirement: Entrada estructurada sin IA

Un envío por la API JSON DEBE (SHALL) procesarse sin llamar al Agente de extracción.

#### Scenario: Life por JSON

- **GIVEN** una solicitud de Life aprobable enviada como JSON
- **WHEN** se procesa
- **THEN** llega a `OFFER_SENT` sin ninguna llamada al modelo

Prueba: `scripts/run_demo.py`

## ADDED Requirements

### Requirement: La respuesta a una Oferta

La respuesta de un bróker a una Oferta DEBE (SHALL) unirse a su Expediente con los mismos controles que cualquier otra. Solo DEBE (SHALL) admitirse la del bróker que hizo la solicitud.

#### Scenario: Contesta otro bróker

- **GIVEN** una Oferta enviada a un bróker
- **WHEN** otro la acepta con la misma referencia
- **THEN** se rechaza y no se emite nada

Prueba: `backend/tests/test_offers.py::test_another_broker_cannot_answer`
