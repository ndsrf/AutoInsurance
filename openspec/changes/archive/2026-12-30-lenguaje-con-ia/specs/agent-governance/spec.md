## ADDED Requirements

### Requirement: Cada acción con IA es un agente

La Clasificación, el Correo, Privacidad, la Ingesta, la Interpretación de cada ramo, la Comprobación, la Investigación y la Redacción de reglas DEBEN (SHALL) tener cada una su versión, prompt, modelo y Kill Switch. Una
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

### Requirement: Golden Dataset de los agentes de apoyo

La Comprobación, Privacidad y el Correo DEBEN (SHALL) tener su propio Golden Dataset. Un visto bueno falso, un dato personal a la vista, un dato de salud sin ver, un texto del bróker cortado o una
referencia inventada DEBEN (SHALL) bloquear la versión aunque acierte todo lo demás. Los que trabajan en las lecturas DEBEN (SHALL) superar además los de decisión, lectura y Clasificación.

#### Scenario: Un modelo con defectos

- **GIVEN** un modelo simulado que inventa o que se deja datos
- **WHEN** se examina
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`

#### Scenario: Fallos que no se compensan

- **GIVEN** un modelo que da todo por bueno o que no oculta nada
- **WHEN** se examina
- **THEN** el informe nombra esos fallos y lo bloquea

Prueba: `backend/tests/test_support_agents.py::test_what_the_inventor_gets_wrong_is_never_made_up_for`

#### Scenario: Peor que la activa

- **GIVEN** un borrador de Privacidad que oculta menos que la versión activa
- **WHEN** se evalúa
- **THEN** no se puede promocionar

Prueba: `backend/tests/test_support_agents.py::test_a_worse_one_is_not_promoted`
