# Especificación: Ramos

**Personas:** [Bróker](../../../docs/personas.md#broker), [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Siniestros sénior](../../../docs/personas.md#senior_claims), [Gobierno IA](../../../docs/personas.md#ai_governance)

## Purpose

Que cada producto de una Compañía, como Property, Life o Ciber, sea una definición que se escribe y se cambia sin programar, con los mismos controles para todos.

## Requirements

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

### Requirement: Un Ramo se prueba y se aprueba antes de usarse

Un Ramo NO DEBE (SHALL NOT) entrar en vigor sin casos en sus dos partes, sin un caso que haga saltar cada criterio ni sin la
aprobación de quien responde de cada parte, que nunca es quien lo ha escrito.

#### Scenario: Un criterio sin caso

- **GIVEN** un ramo con un criterio que ningún caso prueba
- **WHEN** se evalúa
- **THEN** no se puede aprobar y se nombra el criterio

Prueba: `backend/tests/test_lines.py::test_a_line_without_cases_is_not_approved`

#### Scenario: Una instalación sin ese ramo

- **GIVEN** una Compañía que no ofrece Ciber
- **WHEN** evalúa una versión de la Clasificación o de la lectura
- **THEN** no cuentan los casos de Ciber, y los demás se examinan con sus reglas en vigor

Prueba: `backend/tests/test_lines.py::test_an_installation_is_not_examined_on_lines_it_does_not_have`

#### Scenario: Describir un ramo que aún no existe

- **GIVEN** una persona que edita las reglas
- **WHEN** añade un ramo
- **THEN** la pantalla le ofrece solo los datos y las Consultas que el producto conoce

Prueba: `backend/tests/test_lines.py::test_the_screen_knows_how_to_describe_a_line_that_does_not_exist_yet`

#### Scenario: Dos aprobaciones

- **GIVEN** un ramo nuevo con su evaluación superada
- **WHEN** lo aprueban el sénior de suscripción y el de siniestros
- **THEN** entra en vigor. Quien lo escribió y Gobierno IA no pueden aprobarlo

Prueba: `backend/tests/test_lines.py::test_a_new_line_is_approved_by_two_areas_and_never_by_its_author`

#### Scenario: Cambiar un ramo en vigor

- **GIVEN** un sénior de suscripción sin Autorización en ese ramo
- **WHEN** intenta aprobar un cambio suyo
- **THEN** se rechaza hasta que Gobierno IA le fije un límite en él

Prueba: `backend/tests/test_lines.py::test_changing_a_line_needs_authority_in_it`

#### Scenario: Un ramo recién creado

- **GIVEN** un ramo que acaba de entrar en vigor
- **WHEN** se miran las Autorizaciones
- **THEN** nadie tiene límite en él hasta que Gobierno IA lo fija

Prueba: `backend/tests/test_lines.py::test_a_new_line_starts_without_limits_for_anyone`

### Requirement: Sus solicitudes se reconocen y se leen

La plataforma DEBE (SHALL) reconocer las solicitudes en vigor de los Ramos y leer sus campos con las mismas garantías que
las demás: Cita verificada, y Petición al bróker con la pregunta que escribió la Compañía.

#### Scenario: Reconocer una solicitud

- **GIVEN** una nota que habla de una mascota
- **WHEN** llega a la Compañía que tiene ese ramo y a la que no
- **THEN** la primera la reconoce, con IA o por sus palabras, y la segunda no la confunde con otro ramo

Prueba: `backend/tests/test_lines.py::test_its_applications_are_recognised`

#### Scenario: Leer sus campos

- **GIVEN** un formulario del ramo
- **WHEN** se lee
- **THEN** cada dato lleva su cita, y una casilla sin contestar se pide

Prueba: `backend/tests/test_lines.py::test_its_fields_are_read_with_their_quote`

#### Scenario: Preguntar lo que falta

- **GIVEN** una solicitud de Ciber que no dice nada de las copias de seguridad
- **WHEN** se procesa
- **THEN** sale una Petición al bróker con la pregunta del ramo

Prueba: `backend/tests/test_lines.py::test_the_broker_is_asked_with_the_question_of_the_line`

#### Scenario: Quién abre sus Expedientes

- **GIVEN** un Expediente de un Ramo
- **WHEN** lo intenta abrir cada rol
- **THEN** lo ven suscripción y el superusuario, y no siniestros ni Finanzas

Prueba: `backend/tests/test_lines.py::test_who_opens_the_cases_of_a_line`

### Requirement: Suscripción con la definición fijada

Un Expediente de un Ramo DEBE (SHALL) decidirse con la definición que regía al empezar y con las Consultas que esta indica. Lo que una
Consulta no contesta lo resuelve una persona.

#### Scenario: Ciber pregunta a sus fuentes

- **GIVEN** una solicitud de Ciber con siete servicios expuestos en internet
- **WHEN** se consulta su dominio
- **THEN** la decide una persona, con ese motivo

Prueba: `backend/tests/test_lines.py::test_ciber_asks_its_lookups_and_a_person_decides_what_they_find`

#### Scenario: Una fuente que no responde

- **GIVEN** el análisis del dominio falla
- **WHEN** se agotan los reintentos
- **THEN** el Expediente no se detiene ni se aprueba: lo ve una persona

Prueba: `backend/tests/test_lines.py::test_a_lookup_that_fails_needs_a_person`

#### Scenario: El ramo se retira a medias

- **GIVEN** un Expediente que espera al bróker
- **WHEN** la Compañía retira el ramo
- **THEN** el Expediente termina con la definición con la que empezó

Prueba: `backend/tests/test_lines.py::test_an_open_case_keeps_the_definition_it_started_with`

#### Scenario: El nombre de un ramo retirado

- **GIVEN** un ramo que la Compañía ha retirado
- **WHEN** se consulta un Expediente suyo
- **THEN** sigue apareciendo con su nombre

Prueba: `backend/tests/test_lines.py::test_a_line_no_longer_sold_keeps_its_name`

#### Scenario: El ramo ya no existe

- **GIVEN** una solicitud de un ramo que se acaba de retirar
- **WHEN** empieza su Expediente
- **THEN** se rechaza con ese motivo y no se emite nada

Prueba: `backend/tests/test_lines.py::test_a_line_that_the_company_no_longer_has_is_not_issued`

### Requirement: Siniestros con las reglas de su ramo

Un siniestro DEBE (SHALL) pagarse según el ramo de su póliza: tipos de siniestro, sublímites de la póliza, Franquicia y documentos exigidos. Ninguna
definición quita los controles del producto.

#### Scenario: Un siniestro de Ciber

- **GIVEN** una fuga de datos de 1.900 EUR con su factura
- **WHEN** se tramita
- **THEN** se aprueba y se ordenan 1.400 EUR, sin la Franquicia de 500

Prueba: `backend/tests/test_lines.py::test_a_claim_follows_the_rules_of_the_line_of_its_policy`

#### Scenario: Falta un documento exigido

- **GIVEN** el mismo siniestro sin su factura
- **WHEN** se tramita
- **THEN** lo ve una persona y no se paga nada

Prueba: `backend/tests/test_lines.py::test_a_claim_without_a_required_document_needs_a_person`

#### Scenario: Un sublímite

- **GIVEN** una extorsión de 200.000 EUR y un sublímite de 50.000 EUR para rescates
- **WHEN** se calcula lo que se paga
- **THEN** son 50.000 EUR menos la Franquicia, y lo decide una persona

Prueba: `backend/tests/test_lines.py::test_a_sublimit_caps_what_is_paid`

#### Scenario: Los controles del producto

- **GIVEN** un siniestro con el Semáforo de fraude en rojo, o de una póliza sin firmar
- **WHEN** se decide
- **THEN** va a SIU o se rechaza, digan lo que digan las reglas del ramo

Prueba: `backend/tests/test_lines.py::test_no_line_removes_the_controls_of_the_product`

#### Scenario: Una póliza de un ramo retirado

- **GIVEN** una póliza de un ramo que la Compañía ya no vende
- **WHEN** llega un siniestro
- **THEN** se decide con las reglas con las que se emitió

Prueba: `backend/tests/test_lines.py::test_a_claim_of_a_line_no_longer_sold_uses_the_rules_of_its_policy`

### Requirement: Suplementos de suma y coberturas

Un Suplemento de un Ramo DEBE (SHALL) recalcular la prima con la fórmula de su póliza si cambia la suma o añade una cobertura del
ramo. Cualquier otro cambio lo decide una persona.

#### Scenario: Subir la suma asegurada

- **GIVEN** una póliza de Ciber de 250.000 EUR
- **WHEN** se pide subirla a 290.000 EUR
- **THEN** se emite el Suplemento con la diferencia de prima

Prueba: `backend/tests/test_lines.py::test_the_sum_of_a_line_can_be_changed`

#### Scenario: Una cobertura que el ramo no tiene

- **GIVEN** una póliza de Ciber
- **WHEN** se pide añadir Robo
- **THEN** lo decide una persona, con ese motivo

Prueba: `backend/tests/test_lines.py::test_a_coverage_that_the_line_does_not_have_needs_a_person`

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

### Requirement: Herramientas de la Compañía

Una Compañía DEBE (SHALL) poder añadir una Consulta que contesta un servicio suyo, sin cambiar el código del producto. Su fichero dice a qué dirección se llama, qué se envía y qué contesta. Lo que contesta es un dato más
para los criterios y la prima: una Herramienta NO DEBE (SHALL NOT) decidir nada.

#### Scenario: La plantilla

- **GIVEN** la carpeta `herramientas/catastro`, que se copia para hacer otra
- **WHEN** se compara con la que usa la Compañía A
- **THEN** es la misma, y sustituye a la Consulta del producto con ese id

Prueba: `backend/tests/test_tools.py::test_the_template_is_the_one_the_demo_company_uses`

#### Scenario: Un Ramo la usa

- **GIVEN** Property, que consulta Catastro
- **WHEN** entra una solicitud
- **THEN** se pregunta a la Herramienta y su respuesta llega a las reglas

Prueba: `backend/tests/test_tools.py::test_a_tool_feeds_the_rules_of_its_line`

#### Scenario: Un fichero mal escrito

- **GIVEN** una dirección sin https, una contraseña dentro, un texto libre como respuesta o un ejemplo que no encaja
- **WHEN** se comprueba
- **THEN** se rechaza y se dice qué corregir

Prueba: `backend/tests/test_tools.py::test_a_wrong_file_says_what_to_correct`

#### Scenario: Dos fuentes para el mismo dato

- **GIVEN** dos Herramientas que aportan el mismo dato a un Ramo
- **WHEN** se comprueban las reglas
- **THEN** se rechazan

Prueba: `backend/tests/test_tools.py::test_a_tool_cannot_give_a_fact_that_the_line_already_has`

### Requirement: Una Herramienta solo recibe y aporta lo declarado

La plataforma DEBE (SHALL) enviar solo lo que declara el fichero, y solo a un servidor autorizado en la instalación. De la respuesta DEBE (SHALL) usar solo lo declarado, con su tipo comprobado. La contraseña
NO DEBE (SHALL NOT) estar en las reglas.

#### Scenario: Lo que entra y lo que sale

- **GIVEN** un servicio que contesta datos de más
- **WHEN** se le pregunta
- **THEN** recibe solo lo declarado, y lo que sobra se descarta

Prueba: `backend/tests/test_tools.py::test_only_what_is_declared_goes_out_and_comes_in`

#### Scenario: Un servidor sin autorizar

- **GIVEN** unas reglas aprobadas con una dirección que no está en `TOOL_HOSTS`
- **WHEN** toca preguntar
- **THEN** no se le envía nada

Prueba: `backend/tests/test_tools.py::test_only_authorised_servers_are_called`

#### Scenario: Una respuesta que no cumple

- **GIVEN** un servicio que contesta con otro tipo, con demasiados datos, con un error o con una redirección
- **WHEN** se le pregunta
- **THEN** no vale como respuesta, y el error no lleva ni lo enviado ni la contraseña

Prueba: `backend/tests/test_tools.py::test_an_answer_that_breaks_the_contract_is_no_answer`

### Requirement: Sin una respuesta válida decide una persona

Si una Herramienta no contesta bien, el Expediente DEBE (SHALL) verlo una persona, digan lo que digan las reglas. Si contesta que no le consta, se hace lo que dice `si_no_consta`.

#### Scenario: El servicio no funciona

- **GIVEN** una Herramienta que falla
- **WHEN** se agotan los reintentos
- **THEN** el Expediente no se detiene ni se aprueba solo: lo ve una persona, con ese motivo

Prueba: `backend/tests/test_tools.py::test_a_broken_tool_does_not_stop_the_case`

#### Scenario: No le consta

- **GIVEN** una dirección que no está en Catastro, con `si_no_consta: seguir`
- **WHEN** se decide
- **THEN** no es una duda; con un fallo sí lo sería

Prueba: `backend/tests/test_tools.py::test_a_tool_that_failed_always_needs_a_person`

### Requirement: Un comando dice si una Herramienta está bien hecha

`./seguros herramientas comprobar` DEBE (SHALL) llamar al servicio con los ejemplos del fichero y decir qué falla en cada uno.

#### Scenario: Un ejemplo que no coincide

- **GIVEN** un servicio que contesta otro año, o al que le falta la contraseña
- **WHEN** se comprueba
- **THEN** se dice qué ha contestado y qué se esperaba, o qué variable falta

Prueba: `backend/tests/test_tools.py::test_the_probe_says_what_is_wrong`

#### Scenario: Un servicio abierto a cualquiera

- **GIVEN** un servicio que dice pedir contraseña y contesta sin ella
- **WHEN** se comprueba
- **THEN** no pasa la comprobación

Prueba: `backend/tests/test_tools.py::test_the_probe_catches_a_service_that_ignores_the_key`
