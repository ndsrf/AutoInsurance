## MODIFIED Requirements

### Requirement: Cada acción con IA es un agente

La Clasificación, el Correo, Privacidad, la Ingesta, la Interpretación de cada ramo, la Comprobación, el Encaje, la Investigación, las Ofertas, la Redacción de reglas, Preguntas y Aprendizaje DEBEN (SHALL) tener cada una su versión, prompt, modelo y Kill Switch. Una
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
