# Fronteras de seguridad

## Entrada no fiable

Los documentos de los brókeres y la respuesta del modelo se tratan como datos.

- Antes de abrir el Expediente se comprueba en cada documento que sea PDF, PNG o JPEG, su tamaño (15 MB), páginas (1 a 60), que se pueda abrir y la firma EICAR. Un Envío lleva como mucho 10 documentos, 100 páginas y 40 MB. Si uno falla, se rechaza entero. No hay antivirus real.
- El prompt indica que el contenido es externo y que no se obedezcan sus instrucciones. Además, unos patrones buscan frases de prompt injection; si aparecen, el Expediente no se aprueba solo. Son pocos patrones y se pueden esquivar; por eso la Comprobación también busca órdenes escondidas, y cuentan las que vea cualquiera de los dos. En cualquier tipo de Expediente son motivo de revisión, salvo que antes se aplique un rechazo o una derivación a SIU.
- Solo un Formato conocido, leído por código, sigue sin una persona. Lo leído con IA u OCR espera a que alguien lo confirme, también si la decisión fuera un rechazo. La excepción es una factura cuyo número e importe coinciden con los del parte: no aporta datos, solo los confirma.
- Un correo sin PDF pasa los mismos controles de remitente y nunca sigue solo. Su texto se guarda como documento cifrado.
- La Interpretación solo recibe fragmentos que el código ha encontrado en la página. Una instrucción escondida fuera de ellos
  no le llega, pero sí a la Ingesta, que ve el documento entero ya redactado.
- La Clasificación solo propone un tipo de una lista cerrada. Un documento que intenta dar instrucciones, o que habla de la salud de alguien, no se libra de una persona por
  lo que ella diga. Sin la IA no se clasifica, y se trata como si pudiera ser médico. Si puede ser médico, solo lo ve suscripción.
- En una página cubierta por una imagen se lee lo que se ve, con OCR, y no la capa de texto que traiga. El OCR es local y va antes de la redacción de datos personales. No se detecta texto oculto, por ejemplo blanco sobre blanco, en páginas sin escanear.
- La salida del modelo se valida: esquema JSON, conversión de tipos y Cita verificada. La Comprobación no puede dar por bueno un texto o un NIF que no está en la cita, ni una cifra que la contradice; sí puede equivocarse en un sí o no. Lo que no se verifica queda con confianza 0.
- Una respuesta del bróker solo se une a un Expediente abierto de ese mismo bróker; con la referencia de otro se contesta como si no existiera. Pasa los mismos controles que un envío nuevo, no sustituye un dato fiable sin que alguien elija y nunca termina en una decisión automática.
- Un correo sin referencia solo se une solo si coincide con un único Expediente abierto de ese bróker y trae un dato que se esperaba. Un DNI no basta.
- Un Correo sin asignar se guarda cifrado con una clave ligada al cliente que nombra. Si nombra a varios, solo al primero; si no nombra a ninguno, el Crypto-shredding no lo alcanza. Al unirlo se borra la copia; descartado, se conserva.
- Dos solicitudes distintas nunca se mezclan ni se separan solas: lo confirma una persona. Cada una solo ve, abre y reparte los documentos de sus tipos.
- El Encaje solo elige palabras de la lista de la Compañía. Un texto que intente dar instrucciones no aprueba nada: si su respuesta no coincide con lo que está escrito y cambia algo, decide una persona. Si calla, también.
- El agente de Ofertas solo dice qué contesta el bróker. Para emitir hacen falta a la vez su sí, una frase que esté en el correo, ningún punto pendiente y que sea la última Oferta. Un correo que diga que la Oferta ya está aceptada no es una aceptación.
  Un cambio que pida solo se aplica si está en la lista del Ramo, y nunca emite: sale otra Oferta.
  Solo contesta el bróker de la solicitud, con los mismos controles de remitente. Quien pueda escribir desde su buzón puede aceptar, igual que podía enviar la solicitud.
- La cuenta del tomador se guarda cifrada en el PAS y solo sale enmascarada, también en la Oferta. Quien puede abrir el Expediente la ve entera entre los datos leídos. Ni ella, ni la persona asegurada, ni los beneficiarios llegan a los agentes de apoyo ni a un caso guardado.
- La decisión la toma el Motor de reglas. El Agente de extracción no tiene claves del PAS ni del banco.

## Redacción de datos personales

`backend/aip/llm/redaction.py` sustituye IBAN españoles, NIF/CIF, correos y teléfonos por marcadores antes de llamar al modelo. También oculta los nombres y domicilios que el documento identifica con un rótulo («Tomador:», «Dirección del riesgo:»), en todos los sitios donde se repitan. Sin rótulo, las direcciones y razones sociales se reconocen por su forma y las personas con un modelo local (spaCy `es_core_news_md`, `PII_MODEL`). Ninguno acierta siempre: `backend/tests/test_pii.py` mide lo que se escapa. La edad y los antecedentes médicos sí se envían al proveedor cuando `MOCK_LLM=false`, y los datos de salud solo a los de `HEALTH_PROVIDERS` (por defecto `anthropic`). Autorizar uno exige un contrato de tratamiento de datos, que este código no comprueba. Los rótulos son en español: en un documento en otro idioma el detector local puede no ver el nombre.

Después, el agente de Privacidad busca lo que se ha escapado y dice si se habla de la salud de alguien. Para eso ve el texto con lo que el detector no ha ocultado, así que solo trabaja con un modelo local, o con un proveedor que esté a la vez en `PII_PROVIDERS` (vacía por
defecto) y en `HEALTH_PROVIDERS`. Sin ninguno autorizado no se le envía nada: queda la redacción del detector local, y el texto se trata como dato de salud. Si está autorizado y falla, la lectura se detiene. Su traza no guarda ni el texto ni la respuesta. Tampoco acierta siempre.
Ver [ADR 020](adr/020-el-lenguaje-lo-entiende-la-ia.md).

La Clasificación, el Correo y las Ofertas reciben el texto con la misma redacción. El Encaje solo recibe los textos que miran las reglas, como la actividad o la cubierta, también los de un Formato conocido: se ocultan los datos con forma propia y el nombre, NIF y domicilio del Expediente. Si el ramo usa datos de salud, solo trabaja con un proveedor de `HEALTH_PROVIDERS`. La Clasificación recibe las 4 primeras páginas de todo documento sin Formato conocido. Lo hace al entrar, también si después no se abre ningún Expediente.

Un modelo local de Ollama recibe lo mismo, ya redactado, salvo en Privacidad. El texto no sale a ningún proveedor: no hay reserva y los modelos de la nube de Ollama se rechazan por su nombre. Si `OLLAMA_URL`
apunta a otra máquina, viaja hasta ella sin cifrar.

## Modo de pruebas

Con `MODEL_PLAYGROUND=true`, Gobierno IA puede poner en un agente un modelo que no ha pasado el Golden Dataset. Es solo para la demo: está apagado por defecto, se enciende al arrancar
y no existe con `MOCK_LLM=false`. Solo admite modelos simulados y locales, no cambia los umbrales, no toca la versión activa y queda en la auditoría.

## Lo que puede consultar un agente

- La Investigación solo hace las Consultas de la lista de su versión. Lo comprueba el workflow, y el worker solo conoce las de
  `backend/aip/lookups.py`. Todas son de lectura y ninguna llega al PAS ni al banco.
- El NIF y la dirección los pone el código. El modelo recibe la actividad declarada, con el nombre, el NIF y la dirección del
  Expediente ocultos, y lo que contestan las fuentes.
- La actividad la escribe un tercero. Si intenta dar instrucciones, lo peor que consigue es que el agente consulte de menos, y entonces
  decide una persona. El texto libre del modelo solo llega al catálogo de actividades y a la pantalla.

## Preguntas a un Expediente

- Pregunta quien puede abrir el Expediente, y la respuesta solo sale de él. El agente no tiene Consultas ni credenciales, y la operación no escribe nada más que la auditoría y las llamadas a la IA.
- Los documentos los escribe un tercero. Una frase que se apoye en una orden escondida se retira, y una frase falsa sin cita también. Lo que un documento afirma se repite con su cita, sea cierto o no.
- El modelo recibe las fuentes y la pregunta con los datos personales ocultos, como en la lectura. Un Expediente de Life se trata siempre como dato de salud.
- La pregunta y la respuesta no se guardan en claro. Están en la traza, con la clave del Expediente, y el Crypto-shredding las destruye.

## Aprender de las correcciones

- Una propuesta sale de documentos que escribe un tercero. El código rechaza las que parecen una orden, llevan cifras o nombran algo que no está en al menos dos documentos. Después hacen falta el examen y otra persona.
- Las frases se guardan anonimizadas y cifradas, y Privacidad las repasa antes de enviarlas al modelo. Un nombre que no reconozca ninguno de los dos podría quedar en ellas.
- El modelo no recibe quién corrigió ni de qué Expediente es cada ejemplo. Gobierno IA ve las frases, sin Expediente ni valores.
- Para examinar un cambio se vuelven a leer los documentos originales, que no se copian. El informe solo dice si se acertó. Los de un cliente borrado ya no se pueden abrir.
- Cada Compañía tiene su instalación, así que lo aprendido en una no llega a otra.

## Ramos

- Quien define un ramo elige datos, no pasos. Los 4 ojos, el Kill Switch, el tope diario, la Cita verificada y el paso a SIU son del producto y ninguna
  definición los quita (`backend/aip/rules/company.py`).
- Las Consultas de un ramo salen de una lista cerrada o son [Herramientas de la Compañía](#herramientas-de-la-compañía). Todas son de lectura. Al analizar un dominio solo se envía ese dominio, tal como lo escribe el bróker: es un
  tercero y puede poner el de otra empresa. En la demo la fuente es ficticia; con una real habría que limitarla a análisis que no toquen los sistemas ajenos.
- La descripción de un ramo llega al prompt de la Clasificación. La escribe un sénior o Gobierno IA y la aprueba otra persona; ocupa un renglón y 200 caracteres como mucho.
- Las Indicaciones de lectura llegan al prompt de la Ingesta y de la Interpretación tal como se escriben, sin ocultar datos personales: los ejemplos tienen que ser inventados.
  Ocupan un renglón, tienen un máximo de letras y las aprueba otra persona. No quitan la Cita verificada ni ninguna otra comprobación del código.
- «Probar lectura» no guarda el PDF. Con un modelo real, su texto se le envía con la misma redacción que el de un envío, y el consumo queda anotado.
- Los Expedientes de cualquier Ramo los ve suscripción. No hay permisos distintos por ramo: lo que se limita es quién puede aprobar.

## Herramientas de la Compañía

- El servicio es del cliente y corre aparte. No recibe credenciales de la plataforma ni acceso a su base de datos: solo los datos que declara su fichero, como el NIF o una dirección.
- A dónde se llama lo dicen las reglas, que aprueba Gobierno IA. Además, el servidor tiene que estar en `TOOL_HOSTS`, que solo cambia quien administra la instalación. Se compara el nombre: no se comprueba a qué dirección IP
  apunta. No se siguen redirecciones, y con `http` solo se admite un servicio de la misma red.
- La contraseña está en una variable de entorno del servidor, no en las reglas ni en los errores. La reciben `worker-internal`, que pregunta, y el gateway, que prueba los borradores.
- De la respuesta se usa solo lo declarado y con su tipo comprobado, hasta 64 KB. Un servicio que mienta puede cambiar una decisión, como cualquier fuente: por eso lo aprueban dos áreas. No puede quitar los controles
  del producto.
- Los datos enviados quedan fuera del Crypto-shredding. Qué hace con ellos el servicio es responsabilidad de la Compañía.

## Integraciones, CDR y EIAC

- Lo que llega de una Integración se valida entero contra el CDR antes de tocar nada. Después entra como cualquier envío con datos estructurados. A nombre de quién lo dice la sesión.
- Rigen las mismas normas que en las Herramientas: el servidor tiene que estar en `INTEGRATION_HOSTS`, la contraseña va en `INTEGRATION_KEY_<ID>`, no se siguen redirecciones y la respuesta se corta a los 256 KB. Los errores no
  llevan ni lo enviado ni la contraseña.
- Cada Integración recibe solo los eventos que pide y los de los brókeres que declara. **Sin `brokers` recibe los de todos:** el portal lo avisa al revisar las reglas.
- No salen la cuenta bancaria, los datos de salud, el relato de un siniestro ni el Semáforo de fraude. Un siniestro en SIU se cuenta como abierto. Sí salen nombres, NIF, importes y la dirección asegurada.
- Los eventos y el XML se guardan cifrados en la base de datos. **En `data/eiac` el XML está sin cifrar,** porque es lo que se entregaría: en producción esa carpeta debería estar protegida o ser el propio envío.
- El Crypto-shredding vacía los eventos ya enviados de un cliente. No llega a los lotes de EIAC, que son el contrato, ni a lo que guarde un servicio ajeno.
- Gobierno IA ve los conectores y las referencias de sus envíos, pero no el contenido. Los lotes de Siniestros los ven siniestros y Finanzas.

## Casos guardados en el Golden Dataset

- `backend/aip/documents/anonymize.py` sustituye nombres, NIF, direcciones, contactos, cuentas y referencias por datos
  ficticios, también en el título y en los datos esperados. De las fechas queda el año. El PDF y las citas no se guardan.
- Un nombre al principio de una frase o escrito en minúsculas se le puede escapar. Por eso suscripción sénior lee el texto, y
  el servidor solo guarda el que enseñó.
- Se conservan los datos que usan las reglas: edad, profesión, IMC, antecedentes, capital, actividad y año del edificio. Juntos
  podrían señalar a alguien muy singular. Trátalos como datos de salud: los ven suscripción y Gobierno IA.
- El caso no apunta al Expediente ni al cliente, así que el Crypto-shredding no lo borra: hay que retirarlo a mano. La
  auditoría del Expediente dice que se guardó un caso, y quien compare fechas y personas podría relacionarlos.

## Secretos y claves

- Los tokens de servicio (`KMS_TOKEN`, `PAS_API_KEY`, `BANK_API_KEY`, `INGEST_TOKEN`) y las contraseñas están escritos en `docker-compose.yml`. Son solo de desarrollo.
- Solo `worker-finance` recibe la clave del banco y solo `worker-pas` la de escritura del PAS (además de los propios mocks que las verifican).
- `KMS_TOKEN` lo comparten los workers y el gateway, y permite pedir el material de cualquier clave.
- Las claves de Anthropic y OpenAI llegan por variables de entorno a `worker-llm` y al gateway (para clasificar lo que llega, probar un PDF y evaluar borradores).

## Identidad y 4 ojos

- El Auth Server simulado emite JWT RS256 que se validan contra su JWKS (emisor, audiencia y caducidad). Duran 8 horas.
- Qué ve cada rol está en una sola tabla, `backend/aip/security/access.py`: de ella salen el menú y los permisos de la API. Gobierno IA no
  abre Expedientes, pólizas, Lecturas ni pagos. Conserva el nombre de los clientes en «Privacidad», para atender un borrado, y la auditoría.
- El superusuario consulta todo y solo cambia usuarios: `require` le niega cualquier otra operación que no sea de lectura, salvo el
  simulador, que hace de tercero, y probar un PDF. En producción sería una cuenta muy vigilada.
- Un usuario nuevo no puede aprobar nada hasta que Gobierno IA le fija un límite. Pero el superusuario también puede crear a alguien de
  Gobierno IA, sin segunda firma: queda en la auditoría ([ADR 012](adr/012-gestion-de-usuarios.md)).
- El perfil se lee de la base de datos en cada petición. Borrar a alguien o cambiarle el perfil vale al momento, aunque tenga la sesión abierta.
- La identidad viaja con las llamadas a Temporal y las activities actúan en nombre de quien decidió.
- El validador del update `submit_decision` comprueba rol, Responsable, justificación y firmas dentro del workflow, así que ninguna interfaz puede saltárselo. La cookie de sesión solo se acepta en el portal para lecturas.
- Cada persona tiene un límite en cada ramo, en siniestros, en pagos o en primas, según su rol ([ADR 007](adr/007-reparto-y-autorizaciones.md)). La API y el workflow lo leen de la base de datos en cada acción, no de la sesión: quitarlo vale al momento. Lo fija Gobierno IA, con un motivo, y nadie cambia el suyo.
- Lo que se decide sin intervención consta como Sistema, con las versiones aplicadas y la persona que responde de cada una. En un seguro de personas, como Life, el sistema no rechaza: lo hace una persona.
- Se exigen 4 ojos en toda revisión de pago y en suscripción por encima de 10.000.000 EUR (Property) o 1.000.000 EUR (Life). Suplementos, siniestros y primas tienen una sola firma.
- Las reglas las escriben los sénior y Gobierno IA. Las aprueba el sénior del área con Autorización en ella: suscripción (Property, Life y Suplementos), siniestros o Finanzas (pagos y primas). Gobierno IA solo aprueba las Herramientas y las Integraciones. Nunca las aprueba quien las escribió o editó ([ADR 014](adr/014-reglas-por-compania.md)). Quien pausa un agente no puede reactivarlo.
- Un Paquete de reglas son datos que se validan enteros: no ejecuta código, y no puede quitar los controles de `backend/aip/rules/company.py`. Un disparador de PostgreSQL impide cambiar una versión aprobada.
- Un manual que se da a leer a la IA es contenido externo: se le ocultan los datos personales, lo que propone necesita una cita literal y nada se guarda sin una persona.
- No se impide que quien aprobó el siniestro firme su pago; en la demo lo separan los roles de los usuarios.

## Cifrado, KMS y WORM

- AES-256-GCM con una clave por Expediente (el pago comparte la del siniestro). El KMS simulado las guarda envueltas con una clave maestra en un volumen del servicio `codec`. No hay rotación.
- Cifrado: payloads de Temporal y documentos en MinIO. Los datos de cada Expediente van cifrados en PostgreSQL con `DATA_KEY`, una sola clave para la columna. Sin cifrar: el resto de PostgreSQL (título y cliente del Expediente, PAS, banco, avisos, auditoría), los search attributes de Temporal y los PDF de `data/samples`.
- El historial de los Expedientes cerrados se copia a `audit-worm` con Object Lock COMPLIANCE, 365 días por defecto (`WORM_RETENTION_DAYS`). Va con los payloads cifrados.
- El Crypto-shredding exige Expedientes cerrados y solo afecta a claves asociadas a un cliente. Los workers y el gateway guardan claves en memoria hasta 30 segundos.

## Auditoría y trazas

- PostgreSQL rechaza cambiar o borrar la auditoría y encadena cada entrada con un hash. Los servicios entran con
  un usuario que no puede quitar esos disparadores. Quien tenga el usuario dueño sí puede: lo delataría la cadena
  o los tramos ya copiados a WORM.
- La traza de cada llamada al modelo se cifra con la clave del Expediente, así que el Crypto-shredding también la
  borra. Solo la leen Gobierno IA y el superusuario. Una clasificación cuyo Envío no abre ningún Expediente no deja traza, solo su consumo. Las trazas OpenTelemetry no llevan texto de documentos.
- Langfuse es opcional y está apagado (`make langfuse`, [ADR 022](adr/022-langfuse-como-visor.md)). Recibe una copia, en claro, del texto ya redactado de cada llamada de un Expediente. Las que
  pueden llevar datos de salud y las de Privacidad van sin texto. Lo que se le escape a la redacción queda también ahí.
- El Crypto-shredding borra esas copias, y se rechaza entero si las hay y Langfuse no responde. ClickHouse solo las marca: dejan de verse, pero siguen en su disco hasta que reescribe ese trozo.
  El envío en bruto se queda uno o dos días en el bucket `langfuse`. Sin borrado, caducan a los 30 días.
- Quien entra en Langfuse ve todas las copias, con una cuenta única de demo y sin que quede en la auditoría.
- El Codec Server solo descifra datos del namespace que se le pide. El usuario sigue necesitando el rol de acceso, y Gobierno IA no lo tiene.

## Atajos de demo que no deben llegar a producción

- `POST /login` sin contraseña y secreto de bróker `<client_id>-secret`.
- Rutas `/demo/*` del PAS y del banco sin autenticación, y consultas del PAS, banco, fraude y evaluación abiertas.
- `/ingest/email` confía en los resultados SPF, DKIM y DMARC que le envía quien llama.
- Credenciales por defecto de PostgreSQL y MinIO, un solo usuario de aplicación para todos los servicios y tráfico sin TLS.
- Cookie de sesión sin `Secure` y clave maestra del KMS en un fichero local.
