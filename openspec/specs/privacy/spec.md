# Especificación: Privacidad y protección del dato

**Personas:** [Suscripción](../../../docs/personas.md#underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Finanzas](../../../docs/personas.md#finance), [Gobierno IA](../../../docs/personas.md#ai_governance), [Superusuario](../../../docs/personas.md#superuser), [Operación de la plataforma](../../../docs/personas.md#operator)

## Purpose

Reducir los datos personales que ve el modelo, cifrar lo que se guarda y permitir dejar ilegible lo de un cliente.

## Requirements

### Requirement: PII oculta al modelo

El sistema DEBE (SHALL) sustituir IBAN, NIF, correo y teléfono por marcadores antes de llamar al modelo y restaurarlos después.

#### Scenario: Parte de siniestro

- **GIVEN** un documento con NIF e IBAN
- **WHEN** se extrae
- **THEN** el modelo solo recibe marcadores y el resultado conserva los valores

Prueba: `backend/tests/test_agent.py::test_agent_never_sees_personal_data`

#### Scenario: Importes y pólizas

- **GIVEN** un texto con importes, pólizas, teléfono y correo
- **WHEN** se redacta
- **THEN** solo se ocultan teléfono y correo

Prueba: `backend/tests/test_agent.py::test_redaction_leaves_amounts_and_policies_alone`

### Requirement: Historial cifrado y borrable

Los payloads de Temporal DEBEN (SHALL) ir cifrados con la clave del Expediente, de modo que al destruirla sean ilegibles.

#### Scenario: Crypto-shredding

- **GIVEN** un Expediente de Life terminado
- **WHEN** se inspecciona el historial y se destruye la clave
- **THEN** no aparecen nombre ni NIF y el resultado ya no se puede leer

Prueba: `backend/tests/test_workflows.py::test_history_is_encrypted_and_shredding_makes_it_unreadable`

### Requirement: Borrado solo por Gobierno

Solo el rol de Gobierno IA DEBE (SHALL) poder borrar un cliente.

#### Scenario: Rol ajeno

- **GIVEN** una tramitadora de siniestros
- **WHEN** pide el borrado de un cliente
- **THEN** se responde 403; Gobierno lo consigue y el historial queda ilegible

Prueba: `scripts/run_demo.py`

### Requirement: Archivo inmutable

El sistema DEBE (SHALL) archivar en el bucket WORM el historial de los Expedientes cerrados. Con varias copias del
archivador, cada Expediente lo archiva una sola.

#### Scenario: Expediente cerrado

- **GIVEN** un Expediente terminado
- **WHEN** pasa el archivador
- **THEN** figura como archivado

Prueba: `scripts/run_demo.py`

#### Scenario: Dos archivadores a la vez

- **GIVEN** dos copias del archivador y un Expediente cerrado
- **WHEN** las dos intentan archivarlo
- **THEN** solo una escribe en el bucket

Prueba: `backend/tests/test_scaling.py::test_two_archivers_store_a_case_once`

#### Scenario: Lista atrasada

- **GIVEN** un archivador que leyó la lista de pendientes antes de que otro archivara un Expediente
- **WHEN** le llega el turno a ese Expediente
- **THEN** no lo vuelve a escribir

Prueba: `backend/tests/test_scaling.py::test_a_stale_list_does_not_archive_again`

### Requirement: Sesión obligatoria

La API del portal DEBE (SHALL) rechazar las peticiones sin sesión.

#### Scenario: Sin token

- **GIVEN** una petición sin token a `/cases`
- **WHEN** llega al gateway
- **THEN** se responde 401

Prueba: `scripts/run_demo.py`

### Requirement: Casos guardados sin datos personales

Antes de guardar un caso, el sistema DEBE (SHALL) sustituir en el texto del documento, el título y los datos esperados lo que
identifica a alguien: nombres, NIF, direcciones, contactos, cuentas, referencias y el día y mes de las fechas. NO DEBE (SHALL NOT)
guardar el PDF, las citas originales ni una referencia al Expediente o al cliente.

#### Scenario: El agente lo lee igual

- **GIVEN** solicitudes de Property y Life en cuatro maquetaciones, una escaneada
- **WHEN** se anonimizan
- **THEN** no queda el tomador, el NIF ni la dirección, y el Agente de extracción obtiene los mismos datos de riesgo

Prueba: `backend/tests/test_golden.py::test_an_anonymous_case_is_read_like_the_original`

#### Scenario: Texto libre

- **GIVEN** frases con familiares, médicos, hospitales, calles, teléfonos o fechas
- **WHEN** se anonimizan
- **THEN** lo que identifica a alguien no queda en el texto

Prueba: `backend/tests/test_golden.py::test_free_text_does_not_identify_anyone`

#### Scenario: Una palabra dudosa

- **GIVEN** un nombre al principio de una frase, que no se distingue de otra palabra
- **WHEN** se enseña la vista previa
- **THEN** se avisa de esa palabra y la persona puede ocultarla

Prueba: `backend/tests/test_golden.py::test_a_doubtful_word_is_reported_and_a_person_can_hide_it`

#### Scenario: Título y datos esperados

- **GIVEN** un título y unos antecedentes que nombran a personas
- **WHEN** se anonimizan
- **THEN** los nombres tampoco quedan ahí

Prueba: `backend/tests/test_golden.py::test_title_and_expected_values_are_anonymised_too`

### Requirement: Nombres y domicilios ocultos al modelo

El sistema DEBE (SHALL) sustituir por marcadores los nombres y domicilios que el documento identifica con su rótulo, en todos los sitios donde se repitan.

#### Scenario: Nombre repetido en el texto

- **GIVEN** un documento que nombra al tomador dos veces
- **WHEN** se envía al modelo
- **THEN** el nombre no aparece

Prueba: `backend/tests/test_agent.py::test_names_and_addresses_are_hidden_wherever_they_repeat`

### Requirement: Descifrado solo en su namespace

El Codec Server DEBE (SHALL) negarse a descifrar un dato pedido desde un namespace que no es el de su Expediente.

#### Scenario: Otro namespace

- **GIVEN** un Expediente de Life
- **WHEN** se pide su dato desde siniestros
- **THEN** se rechaza

Prueba: `backend/tests/test_controls.py::test_a_key_is_only_decoded_in_the_namespace_of_its_case`

### Requirement: Auditoría encadenada y sin cambios

El registro de auditoría DEBE (SHALL) rechazar cambios y borrados, encadenar cada entrada con un hash y copiarse por tramos al almacenamiento inmutable. Los servicios entran con un usuario de base de datos que no puede desactivar esa protección.

#### Scenario: Copia por tramos

- **GIVEN** tres entradas sin archivar
- **WHEN** pasa el archivador
- **THEN** quedan en un tramo inmutable y no se repiten

Prueba: `backend/tests/test_controls.py::test_the_audit_log_is_copied_to_worm_in_segments`

### Requirement: Cada persona ve solo lo de su rol

El portal y la API DEBEN (SHALL) enseñar a cada persona solo las pantallas y los datos que su rol necesita, según una única
tabla. Gobierno IA supervisa a los agentes y NO DEBE (SHALL NOT) ver Expedientes, pólizas, Lecturas, pagos ni el simulador.

#### Scenario: Menú de cada persona

- **GIVEN** las sesiones de Alex, Ana y Laura
- **WHEN** se arma su menú
- **THEN** Alex ve Gobierno IA y no Pólizas, Ana lo de suscripción y Laura lo de siniestros; Equipo lo ven las tres

Prueba: `backend/tests/test_access.py::test_the_menu_only_offers_what_the_role_can_see`

#### Scenario: Gobierno IA pide una póliza a la API

- **GIVEN** la sesión de Alex
- **WHEN** pide Expedientes, documentos, pólizas, Lecturas o pagos sin pasar por el portal
- **THEN** se responde 403

Prueba: `backend/tests/test_access.py::test_governance_cannot_read_customer_data`

#### Scenario: Pantalla nueva

- **GIVEN** una pantalla del portal que no está en la tabla
- **WHEN** se ejecutan los tests
- **THEN** fallan hasta que se decide quién la ve

Prueba: `backend/tests/test_access.py::test_every_screen_of_the_portal_is_in_the_table`

#### Scenario: Historial en Temporal

- **GIVEN** la sesión de Alex abierta en el portal
- **WHEN** Temporal UI pide descifrar un Expediente
- **THEN** se le niega; suscripción descifra lo suyo y el superusuario, todo

Prueba: `backend/tests/test_access.py::test_temporal_is_decoded_with_the_same_permissions`

#### Scenario: Casos del simulador

- **GIVEN** una tramitadora de siniestros
- **WHEN** abre el simulador
- **THEN** solo le ofrece siniestros y primas

Prueba: `backend/tests/test_access.py::test_the_simulator_only_offers_the_kinds_the_person_sees`

### Requirement: El superusuario no decide

El superusuario DEBE (SHALL) poder consultar todo y gestionar los usuarios, y NO DEBE (SHALL NOT) aprobar, corregir, configurar ni borrar
nada más, para que no sirva de atajo a los límites de cada persona ni a los 4 ojos. Puede manejar el simulador, que actúa como
bróker, firmante o banco.

#### Scenario: Consulta

- **GIVEN** la sesión del superusuario
- **WHEN** consulta cualquier ruta de lectura de la API
- **THEN** ninguna se la niega

Prueba: `backend/tests/test_access.py::test_the_superuser_reads_everything`

#### Scenario: Cambio

- **GIVEN** la sesión del superusuario
- **WHEN** intenta cualquier operación que no sea de usuarios, del simulador ni probar un PDF
- **THEN** se responde 403

Prueba: `backend/tests/test_access.py::test_the_superuser_only_changes_users`

### Requirement: Correos sin asignar, según el rol

Un Correo sin asignar DEBE (SHALL) guardarse cifrado y verse solo si el rol ve alguno de sus Expedientes posibles o el tipo reconocido. Si
no hay ninguna pista, lo ven todos los roles que tramitan. Gobierno IA NO DEBE (SHALL NOT) verlos.

#### Scenario: Cada rol ve los suyos

- **GIVEN** correos con Expedientes posibles de áreas distintas
- **WHEN** suscripción, siniestros y Gobierno IA los piden
- **THEN** cada área recibe los suyos y Gobierno IA, un 403

Prueba: `backend/tests/test_mails.py::test_each_role_sees_its_mails`

#### Scenario: Expediente posible de otra área

- **GIVEN** un correo con Expedientes posibles de dos áreas
- **WHEN** lo abre alguien de una de ellas
- **THEN** ve los de su área y solo cuántos hay en la otra

Prueba: `backend/tests/test_mails.py::test_a_candidate_of_another_area_is_only_counted`

#### Scenario: Sin copias

- **GIVEN** un correo ya unido a un Expediente
- **WHEN** se consulta en la bandeja
- **THEN** su contenido solo está en el Expediente

Prueba: `backend/tests/test_mails.py::test_the_copy_is_erased_once_assigned`

#### Scenario: Derecho al olvido

- **GIVEN** un Correo sin asignar con el NIF de un cliente
- **WHEN** se guarda
- **THEN** su clave queda ligada a ese cliente y se destruye con las suyas

Prueba: `backend/tests/test_mails.py::test_the_key_follows_the_customer`

### Requirement: Documentos de otra área en un envío

Cuando un Envío trae documentos de varias áreas, cada persona DEBE (SHALL) ver y abrir solo los de los tipos de su rol. Del resto solo sabe
cuántos son.

#### Scenario: Cuestionario médico

- **GIVEN** un envío con un cuestionario médico y un parte de siniestro
- **WHEN** lo abre una tramitadora de siniestros
- **THEN** no ve el cuestionario ni puede descargarlo, repartirlo o descartarlo

Prueba: `backend/tests/test_envelopes.py::test_each_area_only_opens_its_documents`

### Requirement: Gestión de usuarios

El superusuario, y nadie más, DEBE (SHALL) poder añadir, editar, borrar y recuperar usuarios. Cada persona tiene un único perfil de una
lista cerrada, y cada cambio queda en la auditoría.

#### Scenario: Otro rol

- **GIVEN** las sesiones de suscripción, siniestros y Gobierno IA
- **WHEN** piden la lista de usuarios o intentan crear uno
- **THEN** se responde 403

Prueba: `backend/tests/test_users.py::test_the_others_cannot_manage_users`

#### Scenario: Alta

- **GIVEN** una persona recién creada con perfil de suscripción
- **WHEN** intenta aprobar un Expediente
- **THEN** entra en el portal, pero no puede decidir hasta que Gobierno IA le fija un límite

Prueba: `backend/tests/test_users.py::test_a_new_user_enters_but_cannot_decide_until_given_a_limit`

#### Scenario: Datos no válidos

- **GIVEN** un usuario repetido, reservado para el sistema o mal escrito, un nombre vacío o un perfil que no existe
- **WHEN** se intenta crear
- **THEN** se rechaza y no se guarda nada

Prueba: `backend/tests/test_users.py::test_a_bad_user_is_not_created`

#### Scenario: Cambio de área

- **GIVEN** una suscriptora con límites
- **WHEN** pasa a siniestros
- **THEN** pierde los límites de suscripción

Prueba: `backend/tests/test_users.py::test_leaving_an_area_removes_its_limits`

#### Scenario: Siempre queda un superusuario

- **GIVEN** un superusuario
- **WHEN** intenta borrarse o cambiar su perfil, o dos se borran el uno al otro a la vez
- **THEN** se rechaza lo que dejaría la plataforma sin ninguno

Prueba: `backend/tests/test_users.py::test_there_is_always_a_superuser`

### Requirement: Permisos actuales en cada petición

El sistema DEBE (SHALL) aplicar a cada petición el perfil que la persona tiene en ese momento, y no el de cuando abrió la sesión.

#### Scenario: Sesión abierta

- **GIVEN** una suscriptora con la sesión abierta
- **WHEN** cambia de perfil y después se la borra
- **THEN** su sesión toma el perfil nuevo y luego deja de valer, en el portal y al descifrar en Temporal UI

Prueba: `backend/tests/test_users.py::test_an_open_session_follows_the_changes`

### Requirement: Borrar a una persona conserva su rastro

Quien se borra DEBE (SHALL) perder el acceso, el reparto y la Autorización, y conservar su nombre en lo que hizo. NO DEBE (SHALL NOT)
borrarse, ni pasar a otra área, a quien tiene Expedientes pendientes a su cargo.

#### Scenario: Borrada y recuperada

- **GIVEN** una suscriptora que ya decidió un Expediente
- **WHEN** se la borra
- **THEN** no recibe más, su nombre sigue en los que decidió y nadie puede reutilizar su usuario; al recuperarla vuelve con sus límites

Prueba: `backend/tests/test_users.py::test_a_deleted_user_gets_nothing_and_keeps_the_name`

#### Scenario: Con Expedientes pendientes

- **GIVEN** una suscriptora Responsable de un Expediente en la Cola humana o Esperando al bróker
- **WHEN** se la intenta borrar o pasar a siniestros
- **THEN** se rechaza hasta que un sénior lo reasigne

Prueba: `backend/tests/test_users.py::test_nobody_leaves_with_pending_cases`

### Requirement: Nombres y direcciones sin rótulo

El sistema DEBE (SHALL) reconocer en local nombres, direcciones y razones sociales que no lleven rótulo y ocultarlos antes de llamar al modelo.

#### Scenario: Texto sin rótulos

- **GIVEN** una carta que nombra a una persona y su calle
- **WHEN** se envía al modelo
- **THEN** no aparecen ni el nombre ni la calle

Prueba: `backend/tests/test_pii.py::test_what_the_local_detector_misses_is_known`

### Requirement: Datos del Expediente cifrados

El sistema DEBE (SHALL) guardar cifrados en PostgreSQL los datos de cada Expediente.

#### Scenario: Consulta directa a la base de datos

- **GIVEN** un Expediente con antecedentes médicos
- **WHEN** se lee la fila
- **THEN** el dato no está en claro

Prueba: `backend/tests/test_health_data.py::test_case_data_is_stored_encrypted_and_still_filterable_by_format`

### Requirement: Datos de salud solo a proveedores autorizados

El sistema DEBE (SHALL) enviar datos de salud solo a los proveedores autorizados en `HEALTH_PROVIDERS` o a uno local, también como respaldo.

#### Scenario: Respaldo no autorizado

- **GIVEN** una solicitud de Life y un respaldo sin autorizar
- **WHEN** falla el principal
- **THEN** el dato no sale hacia el respaldo

Prueba: `backend/tests/test_health_data.py::test_health_data_only_reaches_authorised_providers`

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

### Requirement: El borrado alcanza a las copias de Langfuse

Antes de destruir las claves de un cliente, el sistema DEBE (SHALL) pedir a Langfuse que borre las copias de sus Expedientes. Si las hay y Langfuse no responde, DEBE (SHALL) rechazar el borrado sin destruir nada.

#### Scenario: Langfuse no responde

- **GIVEN** un cliente con copias y un Langfuse caído
- **WHEN** Gobierno IA pide el borrado
- **THEN** se rechaza, la clave sigue viva y se puede repetir

Prueba: `backend/tests/test_langfuse.py::test_erasing_a_customer_also_deletes_the_copies`

#### Scenario: Langfuse apagado después de usarlo

- **GIVEN** un Expediente con copias y la plataforma arrancada sin Langfuse
- **WHEN** se pide el borrado
- **THEN** no se dan por borradas

Prueba: `backend/tests/test_langfuse.py::test_copies_that_exist_block_the_erasure_even_when_langfuse_is_off`
