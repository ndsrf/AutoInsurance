## ADDED Requirements

### Requirement: Golden Dataset del Encaje

El Encaje DEBE (SHALL) tener su propio Golden Dataset y superar además los casos de decisión. Repetir una palabra porque está escrita, cuando el texto dice otra cosa, DEBE (SHALL) bloquear la versión aunque acierte todo lo demás.

#### Scenario: Un modelo que copia las letras

- **GIVEN** un modelo simulado que elige las palabras que aparecen, o que se deja respuestas
- **WHEN** se examina
- **THEN** no supera la evaluación

Prueba: `backend/tests/test_support_agents.py::test_a_flawed_model_does_not_pass`

#### Scenario: No puede aprobar lo excluido

- **GIVEN** ese mismo modelo y un «Taller de pirotecnia»
- **WHEN** se decide
- **THEN** no se aprueba solo

Prueba: `backend/tests/test_fitting.py::test_a_flawed_model_cannot_approve_what_the_words_exclude`

### Requirement: El Encaje solo ve los textos que miran las reglas

El Encaje DEBE (SHALL) recibir solo los textos que nombra una regla y las palabras de la Compañía, sin los datos personales del Expediente. NO DEBE (SHALL NOT) recibir la regla, la prima ni lo que se hará con su respuesta.

#### Scenario: Un nombre dentro de la actividad

- **GIVEN** una actividad que incluye el nombre y el NIF del tomador
- **WHEN** se pregunta al modelo
- **THEN** recibe un marcador en su lugar

Prueba: `backend/tests/test_fitting.py::test_the_model_only_sees_the_text_and_the_words`
