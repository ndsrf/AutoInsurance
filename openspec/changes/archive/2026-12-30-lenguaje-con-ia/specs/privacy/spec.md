## ADDED Requirements

### Requirement: Un agente busca los datos personales

Antes de que otro agente vea un texto, Privacidad DEBE (SHALL) buscar los datos personales que el detector local no ha ocultado, y decir si habla de la salud de alguien. Solo DEBE (SHALL)
poder ocultar más, nunca menos. Si está autorizada y falla, el texto NO DEBE (SHALL NOT) enviarse a nadie más.

#### Scenario: Lo que se escapaba

- **GIVEN** nombres en minúsculas, pasaportes, matrículas y otros datos que el detector local no ve
- **WHEN** trabaja Privacidad
- **THEN** quedan ocultos

Prueba: `backend/tests/test_pii.py::test_the_agent_hides_what_the_detector_misses`

#### Scenario: Datos de salud con cualquier palabra

- **GIVEN** un texto que dice que alguien tiene diabetes o asma
- **WHEN** lo lee Privacidad
- **THEN** se trata como dato de salud

Prueba: `backend/tests/test_pii.py::test_health_data_said_in_any_words_is_recognised`

#### Scenario: Falla

- **GIVEN** Privacidad con un modelo que no responde
- **WHEN** se lee un documento
- **THEN** no se llama a ningún otro agente

Prueba: `backend/tests/test_pii.py::test_if_it_fails_nothing_goes_on`

### Requirement: Quién puede ver el texto sin ocultar

Privacidad DEBE (SHALL) usar solo un modelo local o un proveedor que esté a la vez en `PII_PROVIDERS` y en `HEALTH_PROVIDERS`. Sin ninguno, NO DEBE (SHALL NOT) enviarse nada: oculta solo el detector
local y el texto se trata como si hablara de salud. Gobierno IA DEBE (SHALL) avisar de quién recibe el texto. Su traza NO DEBE (SHALL NOT) guardar ni el texto ni la respuesta.

#### Scenario: Proveedor sin autorizar

- **GIVEN** un proveedor externo que no está en las dos listas
- **WHEN** llega un documento
- **THEN** no recibe el texto sin ocultar

Prueba: `backend/tests/test_pii.py::test_only_an_authorised_provider_sees_the_text_before_hiding`

#### Scenario: Modelo local

- **GIVEN** Privacidad con un modelo local
- **WHEN** llega un documento
- **THEN** lo revisa sin necesitar autorización

Prueba: `backend/tests/test_pii.py::test_a_local_model_needs_no_authorisation`

#### Scenario: Aviso en el portal

- **GIVEN** la lista de proveedores autorizados
- **WHEN** Gobierno IA abre los agentes
- **THEN** sabe quién puede recibir el texto sin ocultar

Prueba: `backend/tests/test_support_agents.py::test_the_portal_says_who_may_see_personal_data`

#### Scenario: Traza sin texto

- **GIVEN** una llamada de Privacidad
- **WHEN** se guarda su traza
- **THEN** constan el modelo y el consumo, y no se puede repetir porque el texto no está

Prueba: `backend/tests/test_pii.py::test_its_text_is_not_kept_in_the_trace`

## MODIFIED Requirements

### Requirement: Nombres y direcciones sin rótulo

El sistema DEBE (SHALL) reconocer en local nombres, direcciones y razones sociales que no lleven rótulo y ocultarlos antes de llamar al modelo.

#### Scenario: Texto sin rótulos

- **GIVEN** una carta que nombra a una persona y su calle
- **WHEN** se envía al modelo
- **THEN** no aparecen ni el nombre ni la calle

Prueba: `backend/tests/test_pii.py::test_what_the_local_detector_misses_is_known`
