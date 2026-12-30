## ADDED Requirements

### Requirement: Otras Franquicias y validez de la Oferta

Cada Ramo DEBE (SHALL) poder decir qué otras Franquicias puede elegir el bróker, por cuánto multiplica cada una la prima y cuántos días vale una Oferta. Una Franquicia mayor NO DEBE (SHALL NOT) subir la prima, y ninguna DEBE (SHALL) bajarla de la mínima del Ramo.

#### Scenario: El precio de cada una

- **GIVEN** un Ramo con dos Franquicias más y una prima mínima
- **WHEN** se calcula la Oferta
- **THEN** cada una lleva su prima, sin bajar de la mínima ni subir de la ofrecida

Prueba: `backend/tests/test_offers.py::test_other_deductibles_never_cost_more_nor_less_than_the_minimum`

#### Scenario: Una Franquicia que no tiene sentido

- **GIVEN** unas reglas con una Franquicia menor que la del Ramo, repetida o que sube la prima
- **WHEN** se comprueban
- **THEN** se rechazan y se dice por qué

Prueba: `backend/tests/test_offers.py::test_deductibles_that_make_no_sense_are_rejected`
