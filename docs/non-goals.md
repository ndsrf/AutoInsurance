# Lo que la demo no hace a propósito

| No objetivo | Qué hay en su lugar |
| --- | --- |
| Kubernetes | Todo se levanta con Docker Compose (`docker-compose.yml`), con un contenedor por pool de workers. Las copias se añaden a mano con `--scale`; no hay escalado automático. |
| mTLS | Las conexiones internas van en claro (HTTP, Temporal sin TLS, MinIO con `secure=False`). Los puertos publicados escuchan solo en `127.0.0.1`. |
| Métricas, Grafana y retención de trazas | Las trazas OpenTelemetry van a un Jaeger en memoria: se pierden al reiniciarlo. |
| Gestionar los prompts o el Golden Dataset en Langfuse | Mandan los de la plataforma, con evaluación y 4 ojos. Langfuse, si se enciende, solo enseña copias de las llamadas y compara modelos ([ADR 022](adr/022-langfuse-como-visor.md)). |
| Entrar en Langfuse con los usuarios del portal | Tiene una sola cuenta de demo. |
| Temporal Worker Versioning | Una sola imagen de worker lleva todas las Versiones de workflow admitidas ([ADR 005](adr/005-versiones-de-workflow.md)). No se mantienen contenedores antiguos, no se migra un Expediente abierto a otra versión y no se puede volver a una imagen anterior con Expedientes de una versión nueva abiertos. |
| Servidor de correo real | El canal de correo es un endpoint que recibe los resultados SPF, DKIM y DMARC como campos del formulario. El simulador y el CLI envían por ese mismo endpoint, así que pasan los mismos controles. |
| Portal o usuario para el bróker | El bróker contesta por correo, SFTP o la API de documentos. Lo que dice por teléfono lo escribe una persona en el Expediente. |
| Enviar correos de verdad | La Petición al bróker se guarda en el registro de avisos y se ve en el simulador. |
| Juntar el PDF y el texto del correo que lo trae | En una solicitud nueva con PDF se lee el PDF y el texto no se tiene en cuenta. En una respuesta del bróker cuentan los dos. |
| Separar dos solicitudes que vienen en el mismo PDF | Se separan documentos, no páginas. |
| Corregir el tipo de un documento en un Expediente abierto | Quien lo atiende lo ve y decide. Suscripción sénior puede guardar el tipo correcto, que sirve para examinar las versiones siguientes ([ADR 013](adr/013-clasificacion-con-ia.md)). |
| Leer Word, Excel o un ZIP | Se admiten PDF, PNG y JPEG. Otro fichero rechaza el Envío entero, y el aviso lo nombra. |
| Entender cualquier informe o cuestionario | La Clasificación solo distingue los tipos de una lista cerrada. Lo que no reconoce, o reconoce con dudas, lo mira una persona. |
| Llevar el texto del correo a los Expedientes que salen de un reparto | Podría hablar de otro cliente. Se lee en «Correos sin asignar» antes de confirmar. |
| Leer las imágenes incrustadas en el texto de un correo | Solo se lee el texto. Las tablas de un correo HTML llegarían como texto seguido. |
| Entender cualquier respuesta | Sin claves, el lector simulado entiende renglones como «Fumador: No» y los PDF de la demo. Lo demás lo completa una persona. |
| Unir por DNI lo que llega por SFTP o por las API | Solo se hace con los correos. En los demás canales hace falta la referencia. |
| Reconocer cualquier referencia del bróker | La busca el agente de Correo. Si no lleva ninguna cifra o no está escrita tal cual, no se guarda. |
| Plazo para los Correos sin asignar | El menú enseña cuántos esperan. No hay alerta ni reparto. |
| Insistir al bróker | Se le pide una vez de forma automática. Si no contesta en plazo, decide una persona. |
| Pedir siempre lo justo | Si un dato está en el documento lo dice la Comprobación. Si no lo ve, puede acabar en una petición innecesaria. |
| Avisar antes de que caduque una Oferta, o reabrirla después | Al vencer se cierra el Expediente y se dice al bróker. Hace falta una solicitud nueva ([ADR 023](adr/023-oferta-antes-de-emitir.md)). |
| Emitir sin Oferta | Toda solicitud nueva la lleva. Los Suplementos, no. |
| Domiciliar recibos o reclamar impagos | Se guarda la cuenta y se concilia lo que llega. No hay remesas SEPA ni se suspende una póliza por un recibo vencido ([ADR 027](adr/027-datos-del-contrato.md)). |
| Impuestos de cada caso | Los escribe la Compañía como una proporción de la prima o de la suma asegurada, por Ramo. No distinguen comunidad autónoma ni clase de riesgo. |
| Repartir la prestación entre beneficiarios | Son un texto, tal como se designaron. |
| Ofrecer una franquicia que no está en las reglas | Lo que pida fuera de la lista del Ramo lo atiende una persona. |
| Negociar solo un descuento, la suma asegurada o una exclusión | No pueden estar en la lista de cambios de un Ramo ([ADR 028](adr/028-cambios-sencillos-en-la-oferta.md)). |
| Cambios sencillos al renovar | En una Renovación solo se elige otra franquicia sin una persona. |
| Decidir solo con lo que entiende la IA | Si el Encaje no coincide con lo que está escrito y eso cambia algo, decide una persona. Los casos de prueba de las reglas comparan solo las palabras ([ADR 021](adr/021-encaje-en-las-reglas.md)). |
| Que la IA recomiende una decisión | Preguntas contesta con lo que consta y su cita. Si se le pide consejo, dice que decide la persona ([ADR 025](adr/025-preguntar-al-expediente.md)). |
| Que la IA aprenda sola | Las correcciones acaban en un borrador que se examina y aprueba otra persona. No se entrena ningún modelo ([ADR 026](adr/026-aprender-de-las-correcciones.md)). |
| Aprender de las decisiones | Solo se aprende de datos mal leídos y tipos de documento. Los criterios y las primas se cambian en Reglas. |
| Buscar fallos repetidos cada cierto tiempo | Lo pide una persona con un botón. |
| Conversar con un Expediente | Cada pregunta se contesta por separado, sin recordar la anterior. Tampoco se pregunta a varios Expedientes a la vez. |
| Entender cualquier pregunta en modo simulado | La IA simulada reconoce palabras como «falta» o «prima» y repite lo anotado. Con otras puede contestar que no consta, o algo que no viene al caso. |
| Leer cualquier Expediente entero al preguntar | Hasta 40 páginas entre todos sus documentos. Los que no caben se nombran en la respuesta. |
| Banco, ERP, PAS o proveedor de firma reales | Son mocks en `backend/aip/services/`. La firma y la confirmación de transferencias se simulan desde el portal. |
| Motor de fraude y APIs de evaluación reales | Reglas fijas sobre datos ficticios (`backend/aip/reference.py`). |
| Histórico real | El bootstrap siembra 60 Expedientes ficticios (`HIS-2026-*`), otros 13 con correcciones de ejemplo y revisiones QA para que los indicadores no empiecen a cero. Sus cifras no significan nada y no tienen historial en Temporal. |
| Un usuario de base de datos por servicio | Los servicios comparten `aip_app`, que no es dueño de las tablas ni puede cambiar la auditoría. Temporal y el arranque usan el usuario dueño. |
| Borrar el contrato emitido | El Crypto-shredding deja ilegibles el historial, los documentos y el archivo WORM, y limpia título y datos en el portal. El PAS conserva las pólizas; tampoco se borran los registros del banco, los avisos al bróker ni el registro de auditoría. |
| Leer bien cualquier PDF en modo simulado | El lector simulado entiende los formatos de `backend/aip/documents/variants.py`. Con otros deja datos sin encontrar y el Expediente espera a una persona. |
| Leer letra manuscrita | El OCR es Tesseract en español, para texto impreso. Lee hasta 12 páginas por documento; las demás se marcan como no leídas. |
| Guardar los envíos cuyo tipo no se reconoce | Se rechazan con 422 y un aviso. Por la API de documentos se puede indicar el tipo. |
| Llevar una Lectura real al Golden Dataset de lectura | Los casos se añaden a mano, con datos ficticios ([cómo](../backend/aip/evals/reading_dataset/README.md)). |
| Aprender formatos solo | Un formato nuevo se añade a mano a `backend/aip/documents/formats.py`. Las revisiones no cambian la Lectura. |
| Pruebas de modelos fuera de la demo | El modo de pruebas no existe con `MOCK_LLM=false`. Un modelo de verdad entra por el Golden Dataset y 4 ojos ([ADR 019](adr/019-modelos-de-prueba-y-locales.md)). |
| Elegir la reserva desde el portal | Un borrador conserva la de la versión activa. Un modelo local no tiene. |
| Evaluar la calidad de un modelo real | Con `MOCK_LLM=true` (por defecto) la extracción la hace un lector determinista (`backend/aip/llm/mock.py`). Los Golden Datasets prueban el recorrido, no la calidad de un modelo. Con una clave, el de lectura y el de Clasificación sí comparan modelos, pero son 26 y 43 casos ficticios. Las 246 preguntas a los agentes de apoyo tienen el mismo límite. |
| Aplicar la lista de herramientas a lo que el workflow consulta siempre | `tool_allowlist` limita lo que elige la Investigación, que es el único agente que elige. En los demás describe las consultas fijas de su workflow, y nadie la comprueba ([ADR 011](adr/011-investigacion-con-lista-cerrada.md)). |
| Investigar algo que no sea la actividad | La Investigación solo busca una actividad que la tarifa no reconoce, en los ramos que la piden, como Property. Las Consultas de la definición de un ramo se hacen siempre. |
| Registro mercantil, catálogo CNAE e inspecciones reales | Unas pocas fichas ficticias en `backend/aip/reference.py`. Los códigos llevan peligros y clases inventados. |
| Cambiar las Consultas de la Investigación desde el portal | Se ve en Gobierno IA. Un borrador conserva la lista de la versión activa. |
| Modo Shadow en todos los agentes | Solo Property y Life calculan la decisión en paralelo. |
| Reparto en siniestros y Finanzas | La cola es de todo el equipo: decide cualquiera cuyo límite cubra el importe. Solo la suscripción tiene Responsable ([ADR 007](adr/007-reparto-y-autorizaciones.md)). |
| Contraseñas, invitaciones y directorio de empresa | El superusuario crea usuarios que entran sin contraseña, como los demás de la demo. No se sincronizan con ningún directorio ni se avisa por correo a la persona. |
| Eliminar del todo a un usuario | Borrarlo le quita el acceso, pero la fila se conserva para que lo que hizo tenga nombre ([ADR 012](adr/012-gestion-de-usuarios.md)). |
| Turnos y vacaciones | Cada persona se marca como disponible o no. Lo que ya tenía lo reasigna un sénior. |
| Pasos distintos en un Ramo | Todos siguen los mismos. Una auditoría técnica antes de emitir, por ejemplo, sigue siendo código ([ADR 015](adr/015-ramos-configurables.md)). |
| Programar una Herramienta desde el portal | Su servicio se hace y se ejecuta fuera ([cómo](../herramientas/README.md)). En Reglas se añade el fichero que lo describe y se elige qué ramo la usa. |
| Herramientas para la Investigación, los pagos o la emisión | Solo contestan a las Consultas de un ramo. Lo demás sigue siendo código ([ADR 029](adr/029-herramientas-de-la-compania.md)). |
| Herramientas que contestan con textos | Números, importes, proporciones, sí o no y opciones. Un texto libre habría que interpretarlo. |
| Conectar de verdad con CIMA | Los ficheros EIAC quedan en `data/eiac` con un acuse simulado. Falta la conexión, que no es pública ([ADR 030](adr/030-interoperabilidad.md)). |
| Cumplir toda la norma de EIAC | Los ficheros cumplen los XSD oficiales de la 07.1, pero faltan datos que pide la documentación: domicilio y sexo del tomador, comisiones y los propios de cada tipo de riesgo ([ADR 030](adr/030-interoperabilidad.md)). |
| Ser compatible con ACORD | El CDR es un esquema propio con su vocabulario. Un sistema que pida el oficial necesita una Integración. |
| Recibir EIAC, o volcar la cartera entera | Solo sale lo que cambia desde que se instala. |
| Recibir pólizas, recibos o siniestros por una Integración | De entrada solo se admiten solicitudes. |
| Una Franquicia en horas | Es un importe. La pérdida de beneficios de Ciber no está entre sus coberturas. |
| Suplementos de cualquier dato de un Ramo | Se recalculan solos la suma y las coberturas. En los ramos que consultan una dirección, también la dirección. Lo demás lo decide una persona. |
| Análisis real de dominios, tasas y límites de Ciber de verdad | Son ficticios: cinco dominios en `backend/aip/reference.py` y las cifras de `companias/compania-a/ramos/ciber/`. |
| Llevar Ciber a una instalación que ya funcionaba | Sus reglas están en la base de datos, no en los ficheros. Se importa la carpeta desde Reglas y se aprueba, como cualquier cambio. |
| Varias Compañías en una instalación | Cada una tiene la suya, con su base de datos ([ADR 014](adr/014-reglas-por-compania.md)). |
| Conectar con el motor de reglas externo de una Compañía | Las reglas se escriben en el portal o se importan en el formato de `companias/`. |
| Reglas en modo Shadow, o en solo una parte de los Expedientes | Una Versión de reglas se aplica a todos los que empiezan desde que rige. Antes, la evaluación dice cuáles de los recientes cambiarían, sin contar los Suplementos. |
| Trasladar las tarifas cambiadas en el Registro de producto | Quien las cambió las vuelve a poner en Reglas. El arranque avisa de que las había. |
| Golden Dataset de la Redacción de reglas | No lo tiene, así que no se puede promocionar una versión nueva de ese agente. Con el modelo simulado solo reconoce unas pocas frases. |
| Indicaciones de lectura en cualquier dato | Las llevan los campos de un Ramo y su importe asegurado. El tomador, el NIF, la fecha de efecto y los datos de siniestros, Suplementos y primas los fija el producto ([ADR 017](adr/017-indicaciones-de-lectura.md)). |
| Añadir desde el portal casos de lectura para un campo nuevo | Sus indicaciones no se pueden aprobar hasta que un caso lo traiga. Se añade a mano al Golden Dataset de lectura o, en Property y Life, guardando un Expediente. |
| Guardar cualquier Expediente en el Golden Dataset | Solo los de Property y Life con PDF. Cualquier otro Ramo se examina con los casos de su definición. Los casos guardados viven en la base de datos: `make eval` y CI usan solo los del código, y `make reset` los borra. |
| Anonimizar sin que nadie lo revise | El código sustituye lo que reconoce y avisa de lo dudoso, pero no reconoce cualquier nombre. Una persona lee el texto antes de guardarlo. |
| Casos del Golden Dataset para todos los agentes | Solo hay casos de Property, Life, Ciber y siniestros. Investigación, Clasificación, Comprobación, Privacidad, Correo, Encaje, Ofertas, Preguntas y Aprendizaje tienen su propio dataset. Una versión nueva de Suplementos, pagos o primas no se puede promocionar hasta que se añadan casos suyos. |
| Renovar o dar de baja por silencio | Si el bróker no contesta a una Oferta de renovación, decide una persona ([ADR 024](adr/024-renovaciones.md)). |
| Heredar el ajuste de prima de un año a otro | La prima de una Renovación se calcula entera. Quien quiera mantener un ajuste lo firma otra vez. |
| Comunicar al tomador | Los avisos de una Renovación van al bróker. No hay carta certificada ni acuse de recibo. |
| Oposición del tomador | Si el cliente no quiere seguir, el bróker rechaza la Oferta. No se comprueba su mes de preaviso. |
