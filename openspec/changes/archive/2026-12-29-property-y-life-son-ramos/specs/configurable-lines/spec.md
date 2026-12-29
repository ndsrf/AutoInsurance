# Delta: Ramos

## MODIFIED Requirements

### Requirement: Un Ramo se define con datos

Una Compañía DEBE (SHALL) poder añadir, cambiar o retirar un Ramo escribiendo su definición en su Paquete de reglas, sin cambiar código:
campos, criterios, fórmula de la prima, coberturas con su sublímite, Franquicia, Consultas, datos calculados y casos de prueba. Sus siniestros
siguen las reglas comunes de la Compañía, salvo que el Ramo traiga las suyas. Property y Life son Ramos.

#### Scenario: Un segundo ramo sin programar

- **GIVEN** una Compañía que solo tiene Property y Life añade «Mascotas» en ficheros
- **WHEN** entra una solicitud completa de ese ramo
- **THEN** la póliza se emite con su prima, sus coberturas y su Franquicia

Prueba: `backend/tests/test_lines.py::test_a_second_line_is_issued_without_new_code`

#### Scenario: La definición va y vuelve en ficheros

- **GIVEN** un paquete con un Ramo
- **WHEN** se exporta y se vuelve a importar
- **THEN** dice exactamente lo mismo y pasa sus casos

Prueba: `backend/tests/test_lines.py::test_a_line_is_written_in_files`

#### Scenario: Una definición que no encaja

- **GIVEN** un sublímite de una cobertura que el ramo no tiene, o una Consulta que no existe
- **WHEN** se comprueba
- **THEN** se rechaza y se dice por qué

Prueba: `backend/tests/test_lines.py::test_a_line_that_makes_no_sense_is_rejected`

#### Scenario: Un nombre que ya usa el producto

- **GIVEN** un ramo que se llama como un trámite o un tipo de documento
- **WHEN** se comprueba
- **THEN** se rechaza

Prueba: `backend/tests/test_lines.py::test_a_line_cannot_take_a_name_of_the_product`

#### Scenario: Las Consultas de Property y Life

- **GIVEN** una solicitud de Property y otra de Life
- **WHEN** se tramitan
- **THEN** las lleva el mismo workflow que a los demás Ramos, con las Consultas que indica su definición

Prueba: `backend/tests/test_old_rules.py::test_property_and_life_ask_the_lookups_of_their_definition`

#### Scenario: Una Consulta con dos datos

- **GIVEN** un Ramo que consulta la mortalidad solo con la edad, o con los datos en otro orden
- **WHEN** se comprueba
- **THEN** se rechaza y se dice qué campos necesita

Prueba: `backend/tests/test_old_rules.py::test_a_lookup_with_two_facts_needs_both_with_their_type`

#### Scenario: Una respuesta escrita de otra forma

- **GIVEN** una tarifa por tipo de protección y un bróker que escribe «BIEs, sin rociadores»
- **WHEN** se calcula la prima
- **THEN** cuenta como BIE

Prueba: `backend/tests/test_old_rules.py::test_a_text_is_reduced_to_the_options_of_the_tariff`

#### Scenario: Un dato que solo se pide si se usa

- **GIVEN** el índice de masa corporal, que usa la Compañía A y no la B
- **WHEN** falta en la solicitud
- **THEN** la A lo pide y la B no

Prueba: `backend/tests/test_old_rules.py::test_a_field_is_asked_only_while_a_rule_uses_it`

## ADDED Requirements

### Requirement: Un seguro de personas no se rechaza solo

Una Compañía DEBE (SHALL) poder decir que los rechazos de un Ramo sean una propuesta para una persona. En un seguro de personas, que es Life o cualquiera que consulte
la tabla de mortalidad, el sistema NO DEBE (SHALL NOT) admitir otra cosa.

#### Scenario: Un seguro de personas con rechazo automático

- **GIVEN** Life, u otro Ramo que consulta la mortalidad, con `rechazo: automatico`
- **WHEN** se comprueba
- **THEN** se rechaza la definición

Prueba: `backend/tests/test_old_rules.py::test_insurance_on_people_is_never_rejected_automatically`

#### Scenario: Otro Ramo que lo prefiere

- **GIVEN** Property con los rechazos como propuesta
- **WHEN** llega una actividad excluida
- **THEN** espera a una persona con el motivo «Propuesta de rechazo»

Prueba: `backend/tests/test_old_rules.py::test_any_line_can_choose_to_propose_its_rejections`
