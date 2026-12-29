## ADDED Requirements

### Requirement: Investigar una actividad que la tarifa no reconoce

En Property, si la actividad se ha leído con confianza y la tarifa no la reconoce, el workflow DEBE (SHALL) dejar que la Investigación elija
Consultas antes de decidir. NO DEBE (SHALL NOT) investigar si la actividad es conocida, si faltan datos o si el Expediente se va a rechazar.

#### Scenario: Actividad conocida

- **GIVEN** una solicitud de oficinas
- **WHEN** se evalúa
- **THEN** no se hace ninguna Consulta

Prueba: `backend/tests/test_research.py::test_a_known_activity_is_not_researched`

#### Scenario: No serviría de nada

- **GIVEN** una actividad excluida, una zona sin cobertura o un dato de la tarifa sin rellenar
- **WHEN** se evalúa
- **THEN** no se investiga

Prueba: `backend/tests/test_research.py::test_no_research_when_it_would_not_help`

#### Scenario: Se corrige la actividad

- **GIVEN** un Expediente investigado
- **WHEN** una persona corrige la suma y después la actividad
- **THEN** solo se investiga de nuevo al cambiar la actividad

Prueba: `backend/tests/test_research.py::test_research_is_repeated_only_if_its_data_change`

### Requirement: Las reglas clasifican, no el agente

La actividad solo DEBE (SHALL) quedar clasificada si el catálogo da un único código para la actividad declarada entera, la empresa lo tiene registrado
y consta su ficha con una clase que está en la tarifa. La prima DEBE (SHALL) calcularla el Motor de reglas con esa clase.

#### Scenario: Dos fuentes coinciden

- **GIVEN** un espacio de coworking que consta igual en el registro mercantil y en el catálogo
- **WHEN** termina la Investigación
- **THEN** la prima es la misma que la de una oficina y la póliza se emite sin intervención

Prueba: `backend/tests/test_research.py::test_two_sources_classify_the_activity_and_the_rules_set_the_price`

#### Scenario: El agente deja de mirar algo

- **GIVEN** una Investigación que se salta una fuente o busca con otras palabras
- **WHEN** las reglas concluyen
- **THEN** la actividad queda sin clasificar

Prueba: `backend/tests/test_research.py::test_skipping_a_source_never_helps`

### Requirement: Lo que las reglas no contemplan va a una persona

Una actividad sin clasificar, un peligro, una inspección desfavorable o la falta de una inspección exigida DEBEN (SHALL) llevar el Expediente a la Cola
humana, con el motivo y con lo que contestó cada fuente.

#### Scenario: Actividad peligrosa

- **GIVEN** una empresa que reacondiciona baterías de litio en un edificio con inspección desfavorable
- **WHEN** se evalúa
- **THEN** espera a una persona, que ve el peligro y la inspección y puede aprobar

Prueba: `backend/tests/test_research.py::test_a_hazard_goes_to_a_person_with_what_was_found`

#### Scenario: Inspección exigida y sin consultar

- **GIVEN** una ficha que exige inspección y un agente que no la pide
- **WHEN** las reglas concluyen
- **THEN** el motivo dice que no consta ninguna

Prueba: `backend/tests/test_research.py::test_a_required_inspection_cannot_be_skipped`

#### Scenario: Sin clasificar

- **GIVEN** una actividad que la tarifa no reconoce
- **WHEN** se decide sin clase confirmada
- **THEN** no se aprueba sin intervención

Prueba: `backend/tests/test_research.py::test_an_unclassified_activity_is_not_approved_alone`
