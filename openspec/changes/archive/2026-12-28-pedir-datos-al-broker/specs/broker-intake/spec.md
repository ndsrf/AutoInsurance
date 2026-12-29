## ADDED Requirements

### Requirement: Respuesta unida a su Expediente

Un envío que lleva la referencia de un Expediente abierto del mismo bróker DEBE (SHALL) unirse a él, sin abrir otro. Puede traer
texto, uno o varios datos en un PDF o la solicitud completa. La referencia va en el asunto o en el texto del correo, en el nombre del
fichero por SFTP o en el campo `reference` de la API de documentos.

#### Scenario: Responde con texto

- **GIVEN** un Expediente que espera al bróker
- **WHEN** llega un correo suyo con la referencia en el asunto y sin adjunto
- **THEN** el dato entra en el mismo Expediente, con la cita del correo

Prueba: `scripts/run_demo.py`

#### Scenario: Responde con la solicitud completa

- **GIVEN** un Expediente que espera al bróker
- **WHEN** llega la solicitud entera por correo con su referencia
- **THEN** se une al mismo Expediente y se puede ver junto a la primera

Prueba: `scripts/run_demo.py`

#### Scenario: Otro bróker

- **GIVEN** la referencia de un Expediente ajeno
- **WHEN** la usa otro bróker
- **THEN** se rechaza con la misma respuesta que si no existiera

Prueba: `scripts/run_demo.py`

#### Scenario: Texto citado

- **GIVEN** una respuesta que arrastra debajo el correo de la petición
- **WHEN** se lee
- **THEN** solo cuenta lo que ha escrito el bróker

Prueba: `backend/tests/test_requests.py::test_the_quoted_request_is_not_an_answer`
