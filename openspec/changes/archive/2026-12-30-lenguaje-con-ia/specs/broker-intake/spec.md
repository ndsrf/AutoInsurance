## ADDED Requirements

### Requirement: El correo lo lee un agente

El agente de Correo DEBE (SHALL) decir dónde empieza el mensaje anterior que arrastra un correo y cómo llama el bróker a su solicitud. El código DEBE (SHALL) comprobar que las dos
cosas están escritas. Si el agente no responde, el correo se DEBE (SHALL) tratar entero y sin Referencia del bróker.

#### Scenario: Referencia inventada

- **GIVEN** una referencia que no está en el correo o que no lleva ninguna cifra
- **WHEN** la propone el agente
- **THEN** no se usa

Prueba: `backend/tests/test_mails.py::test_a_reference_must_be_written_and_carry_a_figure`

#### Scenario: Su examen

- **GIVEN** la configuración inicial del agente de Correo
- **WHEN** se examina con su Golden Dataset
- **THEN** lo supera, sin cortar nada de lo que ha escrito el bróker

Prueba: `backend/tests/test_support_agents.py::test_the_initial_version_passes_its_dataset`

## MODIFIED Requirements

### Requirement: Referencia del bróker

La referencia del Expediente la DEBE (SHALL) crear la plataforma. Si el envío trae la del bróker, DEBE (SHALL) guardarse aparte y servir
de pista solo entre los Expedientes de ese bróker.

#### Scenario: Se reconoce

- **GIVEN** un texto en el que el bróker dice cómo llama a su solicitud
- **WHEN** se lee
- **THEN** se obtiene la Referencia del bróker, y nunca una de la plataforma

Prueba: `backend/tests/test_mails.py::test_broker_reference`

#### Scenario: Sirve para unir

- **GIVEN** un Expediente que espera un dato y tiene guardada la Referencia del bróker
- **WHEN** llega un correo con esa referencia y el dato
- **THEN** se une

Prueba: `backend/tests/test_mails.py::test_the_broker_reference_also_joins`
