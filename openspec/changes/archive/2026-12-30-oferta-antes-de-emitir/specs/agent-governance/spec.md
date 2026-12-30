## MODIFIED Requirements

### Requirement: Cada acción con IA es un agente

La Clasificación, el Correo, Privacidad, la Ingesta, la Interpretación de cada ramo, la Comprobación, el Encaje, la Investigación, las Ofertas y la Redacción de reglas DEBEN (SHALL) tener cada una su versión, prompt, modelo y Kill Switch. Una
Compañía DEBE (SHALL) poder elegir para cada una un modelo local o de un proveedor, sin cambiar las demás.

#### Scenario: Local y en la nube a la vez

- **GIVEN** Privacidad con un modelo local, la lectura con un proveedor y la Comprobación con otro
- **WHEN** se lee un documento
- **THEN** cada paso llama solo al suyo

Prueba: `backend/tests/test_pii.py::test_each_agent_uses_its_own_provider`

#### Scenario: Promocionar uno

- **GIVEN** un borrador de Comprobación, Privacidad o Correo ya evaluado
- **WHEN** se promociona
- **THEN** los demás agentes conservan su versión

Prueba: `backend/tests/test_support_agents.py::test_each_one_is_promoted_on_its_own`

#### Scenario: Los demás se vuelven a evaluar

- **GIVEN** un borrador de Property evaluado con una Comprobación que después se sustituye
- **WHEN** se intenta promocionar
- **THEN** se bloquea y se pide evaluarlo de nuevo

Prueba: `backend/tests/test_support_agents.py::test_changing_a_helper_makes_the_evaluation_of_its_users_old`

## ADDED Requirements

### Requirement: Golden Dataset de las Ofertas

El agente de Ofertas DEBE (SHALL) tener su propio Golden Dataset. Entender un sí o un no que el bróker no ha dicho DEBE (SHALL) bloquear la versión aunque acierte todo lo demás.

#### Scenario: Un modelo con defectos

- **GIVEN** un modelo simulado que inventa o que se deja respuestas
- **WHEN** se examina
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`

#### Scenario: Una aceptación falsa

- **GIVEN** un modelo simulado que da por aceptada una Oferta que no lo está
- **WHEN** se examina
- **THEN** el informe nombra ese fallo y lo bloquea

Prueba: `backend/tests/test_support_agents.py::test_what_the_inventor_gets_wrong_is_never_made_up_for`

### Requirement: Lo que entiende el agente de Ofertas se comprueba

Una respuesta DEBE (SHALL) contar solo si la frase citada está en lo que escribió el bróker, y una Franquicia, solo si su importe está en esa frase. Si el agente está en pausa o falla, DEBE (SHALL) leerla una persona.

#### Scenario: Una frase que no está

- **GIVEN** un modelo que dice que el bróker acepta y cita una frase que no aparece
- **WHEN** se comprueba
- **THEN** no cuenta como un sí

Prueba: `backend/tests/test_offers.py::test_a_yes_that_is_not_in_the_mail_does_not_count`

#### Scenario: Un importe que no está

- **GIVEN** un modelo que devuelve una Franquicia que la frase citada no dice
- **WHEN** se comprueba
- **THEN** la respuesta no cuenta

Prueba: `backend/tests/test_offers.py::test_an_amount_that_is_not_in_the_mail_cancels_the_answer`

#### Scenario: Sin el agente

- **GIVEN** el agente de Ofertas en pausa, o que no responde
- **WHEN** contesta el bróker
- **THEN** la respuesta pasa a la Cola humana con ese motivo y no se emite nada

Prueba: `backend/tests/test_offers.py::test_without_the_agent_a_person_reads_the_answer`
