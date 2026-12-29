## ADDED Requirements

### Requirement: Indicaciones de la Compañía en la lectura

La Ingesta y la Interpretación DEBEN (SHALL) recibir las Indicaciones de lectura de cada campo que se les pide. Una indicación NO DEBE (SHALL NOT) quitar ninguna
comprobación: el dato sigue necesitando una cita que exista y que contenga el valor.

#### Scenario: Los dos pasos las reciben

- **GIVEN** un campo con sus indicaciones
- **WHEN** se lee un documento con IA
- **THEN** los dos pasos las reciben junto a ese campo, y los campos sin indicaciones se piden igual que antes

Prueba: `backend/tests/test_reading_hints.py::test_each_step_receives_the_hints_of_its_fields`

#### Scenario: Otro nombre del mismo dato

- **GIVEN** una Compañía que dice que la facturación también aparece como «Cifra de negocio»
- **WHEN** llega un documento que la llama así
- **THEN** se encuentra el dato con su cita, y si está pero no se entiende, lo mira una persona en vez de pedirlo al bróker

Prueba: `backend/tests/test_reading_hints.py::test_another_name_finds_the_field_and_the_quote_is_still_checked`
