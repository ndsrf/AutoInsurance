# Especificación: Interoperabilidad

**Personas:** [Bróker](../../../docs/personas.md#broker), [Suscripción](../../../docs/personas.md#underwriter), [Suscripción sénior](../../../docs/personas.md#senior_underwriter), [Tramitación de siniestros](../../../docs/personas.md#claims_handler), [Siniestros sénior](../../../docs/personas.md#senior_claims), [Finanzas](../../../docs/personas.md#finance), [Finanzas sénior](../../../docs/personas.md#senior_finance), [Gobierno IA](../../../docs/personas.md#ai_governance), [Superusuario](../../../docs/personas.md#superuser), [Operación de la plataforma](../../../docs/personas.md#operator)

## Purpose

Hablar con brókeres y con otros sistemas en los formatos del sector sin que el núcleo los conozca. El núcleo se traduce a un solo modelo canónico, el CDR, y cada estándar o sistema es un adaptador que parte de él.

### Modelo canónico y su paso a EIAC

El CDR es un esquema propio, con nombres en inglés inspirados en el Core Data Record de ACORD. Está en `backend/aip/interop/canonical/models.py` y se publica en OpenAPI 3.1. Las tablas de paso están en `backend/aip/interop/canonical/catalogs.py`.

| Dato | CDR | EIAC | De dónde sale |
| --- | --- | --- | --- |
| Ramo | `line.dgsfp_code` | `RamoDGS` | `eiac.ramos` de `integraciones.yaml` |
| Aseguradora | `insurer.dgsfp_code` | `CodigoEntidad`, `Emisor` | `eiac.entidad` |
| Mediador | `broker.dgsfp_code` | `IdMediador`, `Receptor` | `eiac.mediadores` |
| NIF, NIE o CIF | `identification.type` | `TipoIdentificacion` | La primera letra del número |
| Forma de pago | `payment_frequency` | `FraccionPago` | La forma de pago del contrato |
| Impuestos y recargos | `premium.charges` | `DatosCargos` | El nombre del cargo y `eiac.cargos` |
| Franquicia | `deductible` | `DatosFranquicias` | La de la póliza |
| Estado de póliza, recibo y siniestro | `status` | `SituacionPoliza`, `SituacionRecibo`, `SituacionSiniestro` | El PAS y el Expediente |

Lo que no tiene código va como no informado (`NI`), con su nombre, y nunca con uno supuesto.

### Eventos

Cada hecho es un CloudEvent 1.0 con una entidad del CDR en `data`. Su `id` es la Clave de idempotencia: `<tipo>:<referencia>`.

| Evento | Entidad | Cuándo | Bloque de EIAC |
| --- | --- | --- | --- |
| `submission.received` | `Submission` | Se han leído los datos de una solicitud | – |
| `quote.offered` | `Quote` | Sale una Oferta | – |
| `policy.bound` | `Policy` | Se firma una póliza | Pólizas |
| `endorsement.issued` | `Endorsement` | Se firma un Suplemento | Pólizas |
| `policy.renewed` | `Renewal` | Se firma una Renovación | Pólizas |
| `receipt.issued` | `Receipt` | Con la firma, uno por Recibo | Recibos |
| `receipt.paid` | `Receipt` | El PAS anota el cobro | Recibos |
| `receipt.mismatched` | `Receipt` | El banco confirma otro importe | Recibos |
| `claim.opened` | `Claim` | Se decide un siniestro, o pasa a investigación | Siniestros |
| `claim.paid` | `ClaimPayment` | Se completa el pago | Siniestros |

Los escriben el PAS y la proyección de los Expedientes en la Bandeja de salida, en la misma transacción que el hecho. Ningún workflow lo sabe: su código y sus historiales no cambian.

### Puertos

`backend/aip/interop/ports.py` define tres: `InboundTranslator` (de fuera al CDR), `OutboundTranslator` (del CDR a fuera) y `TransportConnector` (`deliver` devuelve un acuse; `acknowledgement` lo consulta). El transporte de CIMA es hoy una carpeta local.

### Contrato de una Integración

Está en [integraciones/AGENTS.md](../../../integraciones/AGENTS.md). Resumido: `POST` con JSON, `Authorization: Bearer`, `X-Idempotency-Key` y `X-Integration-Direction`. De entrada contesta una `Submission`; de salida, `ACCEPTED` o `REJECTED`.

### Pantalla `/integrations`

Tres pestañas: **EIAC / CIMA** (pendientes, lotes, validación y XML), **Estándar ACORD / CDR** (un Expediente o una póliza en CDR, OpenAPI y validador) y **Conectores HTTP** (Integraciones, su estado y sus últimos envíos).

## Requirements

### Requirement: Modelo canónico estricto

El sistema DEBE (SHALL) traducir pólizas, solicitudes, Recibos y siniestros al CDR y de vuelta con funciones deterministas, y rechazar todo documento que no cumpla su esquema.

#### Scenario: Ida y vuelta de una solicitud

- **GIVEN** los datos de una solicitud
- **WHEN** se pasan a CDR, a JSON y de vuelta
- **THEN** son los mismos, salvo los que hablan de la salud o la vida de una persona, que no salen

Prueba: `backend/tests/test_interop_cdr.py::test_a_submission_survives_the_round_trip`

#### Scenario: Ida y vuelta de una póliza

- **GIVEN** una póliza del PAS
- **WHEN** se pasa a CDR y de vuelta
- **THEN** conserva tomador, condiciones, prima y Franquicia

Prueba: `backend/tests/test_interop_cdr.py::test_a_policy_survives_the_round_trip`

#### Scenario: Un documento que no cumple

- **GIVEN** un JSON con un campo desconocido, un importe entre comillas o una fecha en otro formato
- **WHEN** se valida
- **THEN** se rechaza y se dice qué campo falla, sin repetir su valor

Prueba: `backend/tests/test_interop_cdr.py::test_what_does_not_follow_the_schema_is_rejected`

#### Scenario: El contrato se publica

- **GIVEN** la API
- **WHEN** se lee su OpenAPI
- **THEN** es la versión 3.1 y trae las entidades del CDR y el CloudEvent que recibe una Integración

Prueba: `backend/tests/test_interop_eiac.py::test_the_contract_is_published_in_openapi`

### Requirement: Bandeja de salida

El sistema DEBE (SHALL) anotar cada hecho una sola vez, en la transacción en la que ocurre, y no detener el negocio si no lo puede traducir.

#### Scenario: Un hecho que no se puede traducir

- **GIVEN** una póliza a la que le falta el nombre del tomador
- **WHEN** se firma
- **THEN** queda firmada, y su movimiento queda rechazado con el motivo

Prueba: `backend/tests/test_interop_eiac.py::test_a_fact_that_cannot_be_translated_does_not_stop_the_business`

#### Scenario: Un hecho ya exportado

- **GIVEN** un movimiento que ya salió en un lote
- **WHEN** se vuelve a anotar el mismo hecho
- **THEN** no cambia ni se exporta otra vez

Prueba: `backend/tests/test_interop_eiac.py::test_an_exported_fact_is_not_rewritten`

#### Scenario: Borrado de un cliente

- **GIVEN** un cliente con movimientos exportados
- **WHEN** se borran sus datos
- **THEN** se vacía el contenido de lo ya enviado, y lo que está pendiente sale antes

Prueba: `backend/tests/test_interop_eiac.py::test_erasing_a_customer_empties_what_was_sent`

### Requirement: Lote diario de EIAC

El sistema DEBE (SHALL) agrupar los movimientos pendientes por aseguradora, bróker, bloque y día en un fichero EIAC, sin ficheros vacíos y sin repetir nada al relanzarlo.

#### Scenario: Póliza nueva

- **GIVEN** una póliza recién firmada
- **WHEN** se ejecuta el lote
- **THEN** sale un fichero de Pólizas y otro de Recibos, cada uno con su `manifest.json`

Prueba: `backend/tests/test_interop_eiac.py::test_a_new_policy_gives_a_lot_of_policies_and_one_of_receipts`

#### Scenario: Suplemento

- **GIVEN** un Suplemento firmado que sube la prima
- **WHEN** se ejecuta el lote
- **THEN** la póliza sale con su Suplemento, y la diferencia como Recibo

Prueba: `backend/tests/test_interop_eiac.py::test_an_endorsement_goes_with_its_policy`

#### Scenario: Prima cobrada

- **GIVEN** un Recibo que ya se exportó como emitido
- **WHEN** se cobra y se ejecuta otro lote
- **THEN** sale una vez como cobrado

Prueba: `backend/tests/test_interop_eiac.py::test_a_collected_premium_is_told_once`

#### Scenario: Prima con descuadre

- **GIVEN** un cobro confirmado por otro importe
- **WHEN** se ejecuta el lote
- **THEN** el Recibo sale con lo esperado y lo recibido

Prueba: `backend/tests/test_interop_eiac.py::test_a_collection_that_does_not_match_is_told`

#### Scenario: Siniestro pagado

- **GIVEN** un siniestro aprobado y pagado
- **WHEN** se ejecuta el lote
- **THEN** salen su apertura y su pago en el bloque de Siniestros, sin el relato del asegurado

Prueba: `backend/tests/test_interop_eiac.py::test_a_paid_claim_says_what_was_paid`

#### Scenario: Bróker sin movimientos

- **GIVEN** tres brókeres y movimientos de dos
- **WHEN** se ejecuta el lote
- **THEN** el tercero no tiene ningún fichero

Prueba: `backend/tests/test_interop_eiac.py::test_each_broker_gets_its_own_and_nobody_an_empty_file`

#### Scenario: Bróker que trabaja solo por correo

- **GIVEN** un bróker apuntado en `eiac.sin_eiac`, con un movimiento nuevo y otro rechazado antes de apuntarlo
- **WHEN** se ejecuta el lote
- **THEN** no se le hace ninguno, sus movimientos dejan de esperar y los demás brókeres reciben los suyos

Prueba: `backend/tests/test_interop_eiac.py::test_a_broker_without_eiac_gets_no_lots`

#### Scenario: Relanzar el mismo día

- **GIVEN** un lote ya ejecutado
- **WHEN** se ejecuta otra vez sin movimientos nuevos
- **THEN** no se crea ningún lote ni cambia ningún fichero

Prueba: `backend/tests/test_interop_eiac.py::test_running_it_again_changes_nothing`

### Requirement: Validación antes de entregar

El sistema DEBE (SHALL) comprobar la estructura del XML con los XSD oficiales de EIAC, y la calidad de cada movimiento antes de entregarlo. Lo que no pasa va a un lote rechazado, con su motivo, y no detiene a los demás.

#### Scenario: Estructura

- **GIVEN** un XML al que le falta un elemento, o con un formato, una longitud o una fecha no válidos
- **WHEN** se comprueba
- **THEN** se dice qué elemento falla

Prueba: `backend/tests/test_interop_eiac.py::test_the_structure_is_checked`

#### Scenario: Recibo que no cuadra

- **GIVEN** un Recibo cuya prima neta más impuestos y recargos no da el total
- **WHEN** se ejecuta el lote
- **THEN** se rechaza con la diferencia, y los demás del bróker se entregan

Prueba: `backend/tests/test_interop_eiac.py::test_a_receipt_that_does_not_add_up_is_not_sent`

#### Scenario: Siniestro huérfano

- **GIVEN** un siniestro de una póliza que no consta como emitida
- **WHEN** se ejecuta el lote
- **THEN** se rechaza, y no se vuelve a intentar hasta que alguien lo pide

Prueba: `backend/tests/test_interop_eiac.py::test_an_orphan_claim_is_not_sent`

#### Scenario: Fechas incoherentes

- **GIVEN** una póliza que vence antes de su efecto
- **WHEN** se ejecuta el lote
- **THEN** ella y su Recibo se rechazan

Prueba: `backend/tests/test_interop_eiac.py::test_dates_must_make_sense`

### Requirement: Integraciones remotas

Una Compañía DEBE (SHALL) poder añadir un traductor HTTP con un fichero de sus reglas, sin cambiar la plataforma. Solo se llama a servidores autorizados, con su clave, sin seguir redirecciones y con límites de tiempo y tamaño.

#### Scenario: Solicitud en el formato de un bróker

- **GIVEN** una Integración de entrada
- **WHEN** el bróker envía una solicitud en su formato
- **THEN** se traduce, se valida y entra como cualquier envío con datos estructurados, a nombre del bróker de la sesión

Prueba: `backend/tests/test_interop_remote.py::test_a_translated_request_enters_like_any_other`

#### Scenario: Respuesta que no es CDR

- **GIVEN** una Integración que contesta otra cosa
- **WHEN** se le envía una solicitud
- **THEN** no se abre ningún Expediente

Prueba: `backend/tests/test_interop_remote.py::test_nothing_enters_if_the_translation_is_wrong`

#### Scenario: Fallo pasajero al enviar

- **GIVEN** una Integración de salida que contesta `503`
- **WHEN** vuelve a funcionar
- **THEN** recibe el evento con la misma Clave de idempotencia

Prueba: `backend/tests/test_interop_remote.py::test_a_passing_failure_is_tried_again_with_the_same_key`

#### Scenario: Cada bróker, lo suyo

- **GIVEN** una Integración de un bróker y eventos de dos
- **WHEN** se envían
- **THEN** solo recibe los suyos, y solo los tipos que pidió

Prueba: `backend/tests/test_interop_remote.py::test_each_event_reaches_only_who_asked_for_it`

#### Scenario: Comprobar el servicio

- **GIVEN** la plantilla `integraciones/ejemplo_broker`
- **WHEN** se ejecuta la comprobación
- **THEN** pasan sus ejemplos, el `401` sin clave y el `503` de un fallo

Prueba: `backend/tests/test_interop_remote.py::test_the_template_passes_its_own_check`

#### Scenario: Aprobarla

- **GIVEN** un borrador de las reglas que cambia una Integración
- **WHEN** se evalúa
- **THEN** se llama al servicio de verdad, y solo si contesta bien puede aprobarla Gobierno IA

Prueba: `backend/tests/test_interop_remote.py::test_governance_approves_an_integration_that_answers`

### Requirement: Quién ve las integraciones

El sistema DEBE (SHALL) enseñar los lotes y el CDR solo a quien puede abrir esos Expedientes. Ejecutar un lote es cosa de un sénior.

#### Scenario: Siniestros

- **GIVEN** un lote de Siniestros
- **WHEN** lo busca suscripción
- **THEN** no lo ve, ni en la lista ni abriéndolo

Prueba: `backend/tests/test_interop_eiac.py::test_claims_are_only_for_who_handles_them`

#### Scenario: Gobierno IA

- **GIVEN** una persona de Gobierno IA
- **WHEN** abre Integraciones
- **THEN** ve los conectores y su estado, sin lotes ni datos de clientes

Prueba: `backend/tests/test_interop_eiac.py::test_governance_sees_the_connectors_and_no_customer`

#### Scenario: Ejecutar un lote a mano

- **GIVEN** movimientos pendientes
- **WHEN** lo pide un sénior
- **THEN** se exportan y puede leer el XML; a otra persona se le niega

Prueba: `backend/tests/test_interop_eiac.py::test_a_senior_runs_the_lot_and_reads_the_xml`
