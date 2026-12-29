## ADDED Requirements

### Requirement: Solicitud escrita en el correo

Un correo de un bróker sin PDF y sin referencia DEBE (SHALL) abrir un Expediente con su texto, que se guarda como documento. Pasa los
mismos controles de remitente que cualquier otro, y su Expediente DEBE (SHALL) esperar a una persona.

#### Scenario: Correo sin adjunto

- **GIVEN** un correo de un bróker registrado con los datos de Property, Life, Suplemento o siniestro en el texto
- **WHEN** llega a `/ingest/email`
- **THEN** abre un Expediente de ese tipo, con todos los datos críticos y su cita

Prueba: `backend/tests/test_steps.py::test_an_email_without_a_pdf_opens_a_case`

#### Scenario: Lo confirma una persona

- **GIVEN** una solicitud sin PDF que las reglas aprobarían
- **WHEN** se procesa
- **THEN** queda en la Cola humana y el motivo dice que llegó solo por correo

Prueba: `scripts/run_demo.py`

#### Scenario: Datos en un correo reenviado

- **GIVEN** un correo del bróker que reenvía debajo el de su cliente
- **WHEN** abre un Expediente
- **THEN** el texto reenviado también cuenta

Prueba: `backend/tests/test_steps.py::test_forwarded_text_counts_in_a_new_request`

#### Scenario: Correo que no es una solicitud

- **GIVEN** un correo sin PDF vacío, sin un tipo reconocible, demasiado largo o que nombra un Expediente que no está abierto o es de otro bróker
- **WHEN** llega
- **THEN** se responde 422 con el motivo y no se abre nada

Prueba: `backend/tests/test_steps.py::test_an_email_that_is_not_a_request_is_rejected`

#### Scenario: Correo sin autenticar

- **GIVEN** una solicitud sin PDF que no supera DMARC
- **WHEN** llega
- **THEN** se responde 403

Prueba: `backend/tests/test_steps.py::test_an_email_without_a_pdf_passes_the_same_checks`

### Requirement: Escribir el correo en el simulador

El Simulador Demo DEBE (SHALL) dejar escribir el asunto y el texto de un correo, con PDF o sin él, y ofrecer un ejemplo por tipo.

#### Scenario: Probar con un texto propio

- **GIVEN** el ejemplo de Property cambiado a mano y «Sin adjunto»
- **WHEN** se envía
- **THEN** se abre un Expediente y se ve lo que se ha entendido junto al texto

Prueba: `e2e/portal.mjs`
