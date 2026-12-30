## ADDED Requirements

### Requirement: La causa de un siniestro se entiende

La cobertura, las exclusiones y los documentos que dependen de la causa de un siniestro DEBEN (SHALL) buscarse también por su significado. Si no está escrita como en las reglas y eso cambia algo, lo DEBE (SHALL) decidir una persona.

#### Scenario: Una gotera

- **GIVEN** una póliza con la cobertura Agua
- **WHEN** llega un parte por «Gotera del vecino»
- **THEN** se propone el pago por Agua y lo decide una persona

Prueba: `backend/tests/test_fitting.py::test_a_claim_told_in_other_words_finds_its_cover`
