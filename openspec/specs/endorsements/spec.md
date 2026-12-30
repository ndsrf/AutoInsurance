# Especificación: Suplementos

**Personas:** [Bróker](../../../docs/personas.md#broker), [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter)

## Purpose

Aplicar cambios a una póliza vigente: comparar lo pedido con lo contratado, calcular la variación de prima y decidir si basta el Motor de reglas.

## Requirements

### Requirement: Solo cambios reales

El sistema DEBE (SHALL) enviar al PAS únicamente los campos que difieren de la póliza vigente, con la variación de prima.

#### Scenario: Suma y cobertura nuevas

- **GIVEN** un Suplemento que sube la suma y añade Robo
- **WHEN** se aprueba solo
- **THEN** el PAS recibe esos dos cambios, una variación positiva y el Expediente queda en `PENDING_SIGNATURE`

Prueba: `backend/tests/test_workflows.py::test_endorsement_sends_only_real_changes`

### Requirement: Póliza vigente obligatoria

Un Suplemento sobre una póliza inexistente DEBE (SHALL) rechazarse. Si la póliza no está vigente, DEBE (SHALL) rechazarse en Property y quedar como propuesta de rechazo para una persona en Life.

#### Scenario: Sin póliza en vigor

- **GIVEN** una póliza que no existe, o una de Property que no está firmada y vigente
- **WHEN** se evalúa
- **THEN** la decisión es rechazo automático

Prueba: `backend/tests/test_rules.py::test_endorsement_routes`

#### Scenario: Póliza de Life sin vigencia

- **GIVEN** una póliza de Life que no está firmada y vigente
- **WHEN** llega un Suplemento
- **THEN** espera a una persona con el motivo «Propuesta de rechazo» y no se puede aprobar

Prueba: `backend/tests/test_authority.py::test_an_endorsement_of_life_is_never_rejected_without_a_person`

### Requirement: Límite de aumento

Un aumento de suma asegurada superior al 25 % o la ausencia de cambios DEBE (SHALL) llevar el Suplemento a la Cola humana.

#### Scenario: En el límite

- **GIVEN** una póliza de 1.000.000 EUR
- **WHEN** se pide 1.250.000 o 1.250.001 EUR
- **THEN** el primero se aprueba y el segundo se revisa

Prueba: `backend/tests/test_rules.py::test_endorsement_routes`

#### Scenario: Aumento del 90 %

- **GIVEN** un Suplemento con aumento del 90 %
- **WHEN** la suscriptora lo rechaza
- **THEN** queda en `REJECTED`

Prueba: `scripts/run_demo.py`

### Requirement: Firma externa

El PAS DEBE (SHALL) aplicar los cambios de un Suplemento a la póliza solo cuando se firma.

#### Scenario: Firma simulada

- **GIVEN** un Suplemento en `PENDING_SIGNATURE`
- **WHEN** se firma desde el simulador
- **THEN** la suma asegurada de la póliza aumenta

Prueba: `scripts/run_demo.py`

### Requirement: Tarifa de la póliza

La variación de prima DEBE (SHALL) calcularse con la Versión de reglas que guarda la póliza, y los límites automáticos son los que rigen
al pedirlo. Una póliza anterior a los Paquetes de reglas conserva la Versión de producto con la que se calculó.

#### Scenario: Suplemento tras cambiar la tarifa

- **GIVEN** una póliza calculada con `v1` y `v2` ya en vigor
- **WHEN** llega un Suplemento
- **THEN** la variación se calcula con `v1` y decide el límite de `v2`

Prueba: `backend/tests/test_company_rules.py::test_an_endorsement_uses_the_prices_of_its_policy_and_the_limits_in_force`

#### Scenario: Póliza anterior a los paquetes

- **GIVEN** una póliza con su Versión de producto y sin Versión de reglas
- **WHEN** llega un Suplemento
- **THEN** la variación se calcula con aquella tarifa

Prueba: `backend/tests/test_product.py::test_an_endorsement_uses_the_tariff_of_its_policy`

### Requirement: Sin edad supuesta

Un Suplemento sobre una póliza de Life sin edad o sin el dato de fumador DEBE (SHALL) pasar a la Cola humana sin
variación de prima, y no se puede aprobar hasta que una persona introduce el dato.

#### Scenario: Póliza sin edad

- **GIVEN** una póliza de Life que no guarda la edad
- **WHEN** llega un aumento de capital
- **THEN** no se calcula con una edad supuesta; una persona la introduce, se calcula y se puede aprobar

Prueba: `backend/tests/test_product.py::test_an_endorsement_asks_for_the_missing_age`

### Requirement: Autorización del ramo de la póliza

Un Suplemento DEBE (SHALL) repartirse y decidirse con la Autorización del ramo de su póliza, para la mayor de las dos sumas: la contratada y la pedida.

#### Scenario: Póliza de Life

- **GIVEN** un Suplemento de una póliza de Life
- **WHEN** se reparte
- **THEN** va a quien tiene límite en Life, aunque otra persona tenga más en Property

Prueba: `backend/tests/test_authority.py::test_an_endorsement_uses_the_authority_of_its_policy`

### Requirement: Solo se consulta lo que puede cambiar

Un Suplemento DEBE (SHALL) repetir solo las Consultas cuya respuesta puede cambiar con lo que pide.

#### Scenario: Una póliza emitida con el formato anterior

- **GIVEN** una póliza de Property emitida con las reglas de entonces, y otra con las de ahora
- **WHEN** las dos piden el mismo aumento de suma
- **THEN** la variación de prima es la misma y no se consulta la siniestralidad

Prueba: `backend/tests/test_old_rules.py::test_a_policy_with_old_rules_can_still_be_changed`

#### Scenario: Cambio de dirección

- **GIVEN** una póliza de Property
- **WHEN** pide otra dirección
- **THEN** se comparan las dos, y una que no se reconoce la ve una persona

Prueba: `backend/tests/test_old_rules.py::test_moving_a_property_policy_compares_both_addresses`

### Requirement: Solo coberturas que ofrece el ramo

Un Suplemento que pide una cobertura que el ramo de la póliza no ofrece DEBE (SHALL) pasar a la Cola humana con ese motivo, y el sistema NO DEBE (SHALL NOT) añadirla
a la póliza. Una póliza conserva las coberturas que ya tenía.

#### Scenario: Una cobertura que no existe

- **GIVEN** una póliza de Property o de Life, con reglas fijadas o anterior a ellas
- **WHEN** pide añadir Terremoto
- **THEN** espera a una persona con el motivo «El ramo no tiene la cobertura Terremoto»

Prueba: `backend/tests/test_company_rules.py::test_a_coverage_that_the_line_does_not_offer_needs_a_person`

#### Scenario: Escrita de otra forma

- **GIVEN** una póliza de Property que conserva una cobertura que el ramo ya no ofrece
- **WHEN** pide añadir «robo»
- **THEN** se aprueba sola, se añade como Robo y conserva las que tenía

Prueba: `backend/tests/test_company_rules.py::test_a_coverage_of_the_line_is_added_however_it_is_written`

### Requirement: Una cobertura pedida con otro nombre

Si un Suplemento pide una cobertura con palabras que el ramo no usa y el Encaje reconoce una sola, el sistema DEBE (SHALL) proponer esa y esperar a una persona. NO DEBE (SHALL NOT) añadirla sin su confirmación.

#### Scenario: Rotura de lunas

- **GIVEN** un ramo con la cobertura Cristales
- **WHEN** se pide «Rotura de lunas»
- **THEN** se propone Cristales y el motivo dice que no está escrito así

Prueba: `backend/tests/test_fitting.py::test_a_cover_with_another_name_is_proposed`

#### Scenario: Espera

- **GIVEN** ese mismo Suplemento
- **WHEN** termina de evaluarse
- **THEN** queda en la Cola humana

Prueba: `backend/tests/test_fitting.py::test_an_endorsement_with_another_name_waits_for_a_person`

### Requirement: Impuestos de un Suplemento

El recibo de un Suplemento DEBE (SHALL) llevar los impuestos de su póliza. Si ya hay una Renovación preparada, sus recibos se calculan de nuevo.

#### Scenario: Más suma asegurada

- **GIVEN** una póliza con impuestos sobre la prima y sobre la suma asegurada
- **WHEN** un Suplemento sube las dos
- **THEN** se cobra la diferencia con los dos impuestos

Prueba: `backend/tests/test_contract.py::test_an_endorsement_pays_the_taxes_of_its_policy`

#### Scenario: Renovación preparada

- **GIVEN** una Renovación aceptada que aún no ha empezado
- **WHEN** se firma un Suplemento
- **THEN** sus recibos suman la prima nueva

Prueba: `backend/tests/test_contract.py::test_an_endorsement_recalculates_the_receipts_of_the_coming_period`
