# Glosario

Las especificaciones y la documentación de `docs/` usan estos términos.

## Términos

| Término | Dónde vive | Definición |
| --- | --- | --- |
| Expediente | `core.cases`, `backend/aip/db.py` | Unidad de trabajo de la plataforma: una solicitud, Suplemento, siniestro, pago o cobro, con su identificador y su workflow. |
| Motor de reglas | `backend/aip/rules/` | Funciones deterministas que calculan primas y coberturas y deciden la ruta de un Expediente. |
| Agente de extracción | `backend/aip/activities/llm.py` | Componente que propone los datos de un documento con su cita. No decide ni tiene credenciales del PAS o del banco. |
| Clasificación | `classification-agent`, `backend/aip/llm/classify.py` | Agente que propone, de una lista cerrada, qué es un documento que no lleva un Formato conocido. Si duda, lo mira una persona. |
| Privacidad | `privacy-agent`, `backend/aip/llm/privacy.py` | Agente que busca los datos personales que el detector local no ha ocultado y dice si un texto habla de la salud de alguien. Solo puede ocultar más. |
| Correo | `mail-agent`, `backend/aip/llm/mail.py` | Agente que separa lo que escribe el bróker del mensaje anterior que arrastra, y encuentra la Referencia del bróker. |
| Ingesta | `ingestion-agent`, `INGEST` en `backend/aip/llm/client.py` | Primer paso del Agente de extracción: localiza el fragmento literal donde está cada dato. Es la misma para todos los ramos. |
| Interpretación | Agente de Property, de Life o de los demás Ramos, `INTERPRET` en `backend/aip/llm/client.py` | Segundo paso del Agente de extracción: dice qué vale cada dato a partir de los fragmentos de la Ingesta. |
| Comprobación | `verification-agent`, `backend/aip/llm/check.py` | Agente distinto del que lee, que dice si cada cita apoya su valor, qué dato se ha quedado sin leer y si hay órdenes escondidas. Solo puede quitar confianza. |
| Encaje | `matching-agent`, `backend/aip/llm/matching.py`, `backend/aip/rules/fitting.py` | Agente que dice qué palabras de las reglas de la Compañía describen lo que ha escrito el bróker. No decide: si cambia algo respecto a lo que está escrito, lo ve una persona. |
| Preguntas | `question-agent`, `backend/aip/llm/questions.py` | Agente que contesta a quien tiene un Expediente delante, con la cita de cada frase. No decide ni recomienda, y lo que no puede citar no se enseña. |
| Aprendizaje | `learning-agent`, `backend/aip/llm/learning.py` | Agente que junta las correcciones del mismo fallo y propone el cambio más pequeño que lo arregla. No lo aplica: lo aprueba otra persona. |
| Corrección | `core.corrections`, `backend/aip/corrections.py` | Un dato que leyó la IA y ha cambiado una persona, con su motivo. Solo enseña si la IA lo leyó mal. |
| Fallo repetido | `core.learning_groups`, `backend/aip/learning.py` | Correcciones del mismo dato con la misma causa, y el cambio que se propone para que no se repita. |
| Fuente | `Source` en `backend/aip/contracts.py`, `backend/aip/dossier.py` | Lo que puede citar una respuesta: una frase que la plataforma ha anotado en el Expediente o una página de sus documentos. |
| Investigación | `research-agent`, `backend/aip/workflows/research.py` | Bucle en el que un agente elige Consultas cuando la tarifa de un Ramo que lo pide, como Property, no reconoce la actividad. No clasifica ni pone precio: lo hace el Motor de reglas. |
| Consulta | `backend/aip/lookups.py` | Pregunta a una fuente de una lista cerrada. En la Investigación la elige el agente, si está en su versión (`tool_allowlist`). Las de un Ramo están en su definición y se hacen siempre. |
| Herramienta | `herramientas/`, `backend/aip/tools.py` | Consulta que añade una Compañía: un servicio web suyo y un fichero que dice dónde está, qué se le envía y qué contesta. Aporta datos y no decide. |
| CDR | `backend/aip/interop/canonical/`, `GET /interop/cdr/schemas/{entidad}` | Modelo canónico con el que la plataforma habla con otros sistemas. Toma nombres del Core Data Record de ACORD, pero el esquema es propio. |
| EIAC | `backend/aip/interop/adapters/eiac.py` | Estándar español de intercambio entre aseguradoras y mediadores, en XML. La plataforma genera los bloques de Pólizas, Recibos y Siniestros. |
| CIMA | `backend/aip/interop/transport.py` | Plataforma por la que circulan los ficheros EIAC. Aquí está simulada con una carpeta. |
| Bandeja de salida | `interop.outbox`, `backend/aip/interop/outbox.py` | Hechos del negocio que interesan fuera, anotados en la misma transacción en la que ocurren. |
| Lote EIAC | `interop.eiac_batches`, `backend/aip/interop/batch.py` | Fichero con los movimientos de un bróker en un bloque y un día, y su acuse. |
| Integración | `integraciones/`, `backend/aip/interop/adapters/remote_http.py` | Traductor entre el CDR y el formato de un bróker u otro sistema: un servicio web suyo y un fichero que lo describe. No decide. En el portal, conector. |
| Lectura | `backend/aip/llm/reading.py` | Paso de un PDF o un correo a datos con su página y su cita, antes de decidir nada con ellos. |
| Formato conocido | `backend/aip/documents/formats.py` | Maquetación de PDF que el código sabe leer entera sin IA. Si un documento no encaja del todo, no lo es. |
| Revisión de lectura | `core.reading_reviews` | Lo que una persona dice de una Lectura: correcta, o qué campos están mal. No aprueba el Expediente. |
| Cita verificada | `backend/aip/llm/client.py` | Texto que aparece literalmente en la página indicada y apoya el valor según la Comprobación. Además, el código exige que contenga el texto o el NIF y que sus cifras no lo contradigan. |
| Cola humana | `Queue` en `backend/aip/contracts.py` | Expedientes en `PENDING_REVIEW` que esperan la decisión de una persona (suscripción, siniestros o finanzas). |
| Autorización | `core.authority_limits`, `backend/aip/rules/authority.py` | Importe máximo que una persona puede aprobar en un área: cada Ramo, siniestros, pagos o primas. Con 0 no puede hacer nada en ella. No es el rol. |
| Responsable | `assigned_to` en `core.cases` | Persona a la que se ha asignado un Expediente de suscripción. Es la única que lo decide, corrige o pide datos. |
| Carga | `effort` en `backend/aip/rules/authority.py` | Suma de lo que pesan los Expedientes pendientes de una persona, según su dificultad y su plazo. |
| Responsable de las reglas | `responsible` en `core.agent_versions`, `responsibles` en `core.rule_versions` | Persona que responde de la versión de un agente, o de una parte de una Versión de reglas: quien la aprobó. Aparece en lo que esa versión decide sin intervención. |
| Petición al bróker | `backend/aip/rules/requests.py` | Mensaje con todos los datos que faltan en un Expediente y su referencia. Sale sola si no hay otra duda; si la hay, la envía una persona. |
| Respuesta del bróker | `broker_reply` en `backend/aip/workflows/base.py` | Texto, o uno o varios documentos, que se unen a un Expediente por su referencia, por las pistas que trae o a mano. Propone datos; los confirma una persona. |
| Envío | `backend/aip/rules/envelope.py` | Todo lo que un bróker manda junto: los adjuntos de un correo, los ficheros de una llamada a la API o una carpeta en SFTP. |
| Tipo de documento | `DocType` en `backend/aip/contracts.py` | Qué es cada documento de un Envío: solicitud, documento médico, informe, factura, Sin datos o sin reconocer. Lo dice el código si es un Formato conocido, y si no lo propone la Clasificación. |
| Sin datos | `NO_DATA` en `backend/aip/contracts.py` | Documento que se guarda y no se lee, como un logotipo o unas condiciones generales. |
| Correo sin asignar | `core.mails`, `backend/aip/services/gateway/mails.py` | Envío de un bróker que no se ha podido unir con seguridad a un Expediente, o que trae varias solicitudes. Una persona lo une, lo reparte, abre uno nuevo o lo descarta. |
| Referencia del bróker | `broker_reference` en `core.cases` | La que usa el bróker para su operación. Es una pista entre sus Expedientes; no sustituye a la nuestra. |
| Oferta | `Offer` en `backend/aip/contracts.py`, `backend/aip/workflows/offers.py` | Precio y condiciones que se envían al bróker cuando una solicitud está aprobada. Lleva número y caducidad. La póliza se emite con lo que dice la última, y solo si la acepta. |
| Ofertas | `offer-agent`, `backend/aip/llm/offers.py`, `backend/aip/rules/offers.py` | Agente que dice qué contesta el bróker a una Oferta. No decide: si no es un sí claro a la última, el código la vuelve a ofrecer o la lleva a una persona. |
| Esperando al bróker | Estado `WAITING_BROKER` | Expediente con una Petición al bróker sin contestar. Está fuera de la Cola humana hasta que llega la respuesta o vence el plazo. |
| 4 ojos | `backend/aip/rules/finance.py` | Dos firmas de aprobación de personas distintas. |
| Kill Switch | `core.kill_switches` | Interruptor por agente que detiene sus acciones automáticas. |
| Referencia externa | `id` en `pas.policies` | Número `POL-…` de la póliza, el que ven el cliente y el bróker. |
| Referencia interna | `internal_ref` en `pas.policies` | Número `PAS-…` que el PAS da a la póliza al emitirla. Solo para la aseguradora. |
| Póliza sin firmar | `pas.policies`, sin `signed_at` | Póliza emitida que todavía no ha pasado la firma externa. No admite siniestros ni Suplementos. |
| Cambios del bróker | `cambios_del_broker` en `condiciones.yaml`, `backend/aip/rules/changes.py` | Lo que el bróker puede pedir al contestar a una Oferta sin que lo vea nadie: fecha de efecto, forma de pago y coberturas. La lista es de cada Ramo. |
| Franquicia | `deductible` en el PAS | Parte del importe de un siniestro que no se paga. La fija la Versión de reglas: 150 EUR en Property de la Compañía A. El Ramo puede admitir otras, que el bróker elige en su Oferta. |
| Semáforo de fraude | `backend/aip/services/fraud.py` | Nivel GREEN, AMBER o RED que devuelve el motor de fraude simulado. |
| SIU | Estado `SIU` | Unidad de investigación de fraude a la que se deriva un siniestro. |
| Tope diario | `core.daily_payouts` | Suma máxima de pagos automáticos por día natural de Madrid, según las reglas de la Compañía (50.000 EUR en la A). |
| Clave de idempotencia | Cabecera `Idempotency-Key` | Identificador que hace que repetir una petición no repita su efecto. |
| Golden Dataset | `backend/aip/evals/golden_dataset.json` | Veinticinco casos con resultado esperado que una versión de agente debe superar, más los Casos guardados. |
| Golden Dataset de lectura | `backend/aip/evals/reading_dataset/` | Documentos y correos con los datos que hay que sacar de cada uno. Una versión que los lea peor que la activa no se promociona. |
| Golden Dataset de Investigación | `backend/aip/evals/research_dataset.json` | Once actividades raras, con lo que contesta cada fuente y las Consultas que hay que hacer. Una versión de la Investigación debe superarlo para promocionarse. |
| Golden Dataset de Clasificación | `backend/aip/evals/classification_dataset.json` | Cuarenta y tres documentos ficticios con su tipo. Una versión que acierte menos que la activa en un tipo, o que falle un documento médico, no se promociona. |
| Golden Dataset de los agentes de apoyo | `verification_dataset.json`, `pii_dataset.json`, `mail_dataset.json`, `matching_dataset.json`, `offer_dataset.json`, `questions_dataset.json` y `learning_dataset.json` en `backend/aip/evals/` | Doscientas ochenta y cuatro preguntas con su respuesta para la Comprobación, Privacidad, el Correo, el Encaje, las Ofertas, Preguntas y Aprendizaje. Un visto bueno falso, un dato a la vista, un texto cortado o una palabra repetida sin entenderla bloquean la versión. |
| Caso guardado | `core.golden_cases` | Texto anonimizado de un Expediente raro, con el resultado que suscripción sénior considera correcto: la decisión y los datos, o el tipo de un documento. Se suma al Golden Dataset de ese agente. |
| Modelo simulado | `MODELS` en `backend/aip/llm/mock_models.py` | Sustituto de un modelo de IA que responde siempre igual. Los hay con defectos a propósito: `inventor`, `descuidado`… |
| Modelo local | Proveedor `ollama` | Modelo de IA de verdad que se ejecuta con Ollama en una máquina propia, sin claves. |
| Langfuse | `backend/aip/langfuse.py` | Visor opcional con una copia ya redactada de las llamadas a la IA, para mirarlas y comparar modelos. No decide ni guarda versiones. |
| Modo de pruebas | `MODEL_PLAYGROUND`, estado `trial` | Permite en la demo que un agente use un Modelo simulado o local sin pasar por el Golden Dataset. La versión activa no cambia. |
| Superusuario | `super.lectura`, rol `superuser` | Usuario que consulta todo y gestiona los usuarios. No puede aprobar ni cambiar nada más. Maneja el simulador. |
| Perfil | `PROFILES` en `backend/aip/security/access.py` | Lo que se elige al dar de alta a una persona: suscripción, siniestros o Finanzas, cada una también sénior, Gobierno IA o Superusuario. Lleva sus roles, no sus límites. |
| Resumen del área | `/dashboard`, `backend/aip/dashboard.py` | Pantalla de inicio de un sénior: lo que espera ahora y cómo ha ido el periodo en suscripción, siniestros o Finanzas. No decide nada. |
| Tiempo hasta decidir | `attention` en `backend/aip/dashboard.py` | Lo que pasa un Expediente en la Cola humana hasta que se decide, sin lo que se espera al bróker. |
| QA Sampling | `backend/aip/services/gateway/quality.py` | Revisión a posteriori de una muestra de decisiones automáticas. |
| Override rate | `GET /qa/kpis` | Proporción de revisiones QA en desacuerdo en los últimos 30 días. Alerta por encima del 12 %. |
| Claim Check | `backend/aip/storage.py` | El documento se guarda cifrado en MinIO y por Temporal viaja solo su referencia y su SHA-256. |
| Crypto-shredding | `backend/aip/services/codec_server.py` | Destrucción de las claves de un cliente para que sus datos cifrados sean irrecuperables. |
| WORM | Bucket `audit-worm` | Almacenamiento de escritura única con Object Lock en modo COMPLIANCE. |
| Suplemento | `pas.endorsements` | Modificación de una póliza vigente, pendiente de firma hasta que se aplica. |
| Prima neta | `premium` en el PAS, `net` de `Billing` | Precio de un año de seguro, sin recargo por fraccionar ni impuestos. Es la que miran las reglas. |
| Recibo | `Receipt` y `Billing` en `backend/aip/contracts.py`, `backend/aip/rules/billing.py` | Cada uno de los cobros de una póliza, con su parte de prima, recargo e impuestos. El segundo de POL-2026-8801 es POL-2026-8801-R2. |
| Persona asegurada | `insured_name` en `pas.policies`, `backend/aip/rules/contract.py` | De quién es la vida o la salud que se asegura. Puede no ser el tomador, que es quien contrata y paga. |
| Renovación | Expediente `REN-…`, `backend/aip/workflows/renewal.py`, `pas.renewals` | Revisión de una póliza que vence: siniestros, prima y una propuesta de renovar igual, cambiar condiciones o no renovar. Si el bróker acepta, el PAS guarda el periodo siguiente. |
| Vencimiento | `effective_to` en `pas.policies`, `backend/aip/renewals.py` | Último día del periodo de una póliza. |
| Siniestralidad | `ratio` de `ClaimsRecord` en `backend/aip/contracts.py` | Importe de los siniestros del periodo dividido entre la prima. Con 3, los siniestros han costado tres primas. |
| Conciliación de primas | `PremiumReconciliationWorkflow` | Cotejo de una transferencia recibida con la prima pendiente en el PAS. |
| Historial | `backend/aip/history.py` | Pasos de una póliza o de un Expediente en orden, cada uno automático, de una persona o de un tercero (bróker, firmante o banco). |
| Versión de workflow | `backend/aip/workflow_versions.py` | Número entero del comportamiento con el que arrancó un Expediente; lo conserva hasta que se cierra. No es la versión de un agente. |
| Compañía | `COMPANY`, `companias/` | Aseguradora para la que se instala la plataforma. Cada una tiene su instalación, su base de datos y sus reglas. |
| Paquete de reglas | `companias/<compañía>/`, `backend/aip/rulebook.py` | Reglas de una Compañía en ficheros: criterios, fórmula de la prima, límites, Campos propios y casos de cada parte. |
| Ramo | `ramos/<id>/` de un Paquete de reglas, `Line` en `backend/aip/rulebook.py` | Producto que define una Compañía sin programar, como Property, Life o Ciber: campos, criterios, prima, coberturas, Consultas y, si no siguen las comunes, las reglas de sus siniestros. |
| Dato calculado | `calculados` en `ramo.yaml` | Dato que sale de otros de la solicitud: la diferencia entre dos números, o si un texto declara algo. |
| Sublímite | `sublimites` en `condiciones.yaml` | Lo más que se paga por una cobertura de un Ramo, aunque la suma asegurada sea mayor. |
| Versión de reglas | `core.rule_versions` | Contenido de un Paquete de reglas en un momento dado. Una aprobada no se cambia. Cada Expediente conserva la suya. |
| Criterio | `criterios.yaml` | Condiciones sobre datos conocidos, con un resultado y un motivo: rechazar, que lo mire una persona, SIU. |
| Campo propio | `campos.yaml` | Dato que una Compañía necesita y el producto no conoce, con su pregunta para el bróker. |
| Indicaciones de lectura | `como_leerlo`, `tambien_aparece_como`, `no_confundir_con` y `ejemplo` en `campos.yaml` y en la `suma` de `ramo.yaml` | Lo que una Compañía explica a la IA sobre un campo de un Ramo. Forman parte de la Versión de reglas, no del prompt. |
| Redacción de reglas | `rules-agent`, `backend/aip/llm/manual.py` | Agente que propone reglas a partir de un manual, cada una con su cita. No guarda ni aprueba nada. |
| Registro de producto | `core.product_versions`, `backend/aip/products.py` | Tarifas de Property y de Life anteriores a los Paquetes de reglas. Solo lo usan los Expedientes y las pólizas de entonces. |
| Versión de producto | `product_version` en el PAS | Versión del Registro de producto con la que se calculó una póliza. No es la versión de un agente ni la de workflow. |

## Sinónimos prohibidos

| Sinónimo | Usa |
| --- | --- |
| `endoso` | Suplemento |
| `ticket` | Expediente |
| `caso clínico` | Expediente |
| `interruptor de emergencia` | Kill Switch |
| `doble check` | 4 ojos |
| `deducible` | Franquicia |
| `bandeja manual` | Cola humana |
| `motor de IA` | Agente de extracción o Motor de reglas, según el caso |
| `semáforo antifraude` | Semáforo de fraude |
| `clave de deduplicación` | Clave de idempotencia |
| `borrado criptográfico` | Crypto-shredding |
| `muestreo de calidad` | QA Sampling |
