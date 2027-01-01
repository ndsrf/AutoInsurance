# AutoInsurance

Demo completa de una plataforma de seguros con agentes de IA. Recibe las solicitudes de los brókeres, lee sus documentos, decide lo que
está claro y lleva a la persona adecuada lo que no. Cubre suscripción, suplementos, renovaciones, siniestros, pagos y cobro de primas. Los sistemas
externos son simulados y todo funciona en tu máquina, sin claves ni configuración.

El principio que la ordena: **el modelo propone, el código determinista decide.**

![Un expediente pendiente de decisión: frase dudosa resaltada en el PDF, motivos, decisión y simulador](docs/capturas/suscripcion-confianza-baja.webp)

La lectura de la cubierta es dudosa, así que el caso espera a una persona, con la frase resaltada y los motivos.

[Qué hace](#qué-hace) · [Cómo funciona](#cómo-funciona) · [Arrancar](#arrancar) · [Así se ve](#así-se-ve) ·
[Recorrido de 5 minutos](#recorrido-de-5-minutos) · [Desde la terminal](#desde-la-terminal-o-con-una-ia) ·
[Cómo está hecho](#cómo-está-hecho) · [Manual](docs/manual.md)

## Qué hace

| Parte | Qué resuelve |
| --- | --- |
| [Entrada](#entra-un-envío) | Correo, API y SFTP. Rechaza correos suplantados y brókeres sin registrar. Admite varios documentos por envío y clasifica cada uno |
| [Lectura](docs/manual.md#cómo-se-lee-un-pdf) | Saca cada dato con su página y su cita. Los formatos conocidos se leen con código; los demás, los escaneados y los correos sin PDF, con IA, y los confirma una persona |
| [Suscripción](#se-decide-la-solicitud) | Property, Life y Ciber, sus suplementos y sus renovaciones. Calcula la prima, consulta fuentes externas e investiga las actividades que la tarifa no conoce |
| [Oferta](docs/manual.md#la-oferta-al-bróker) | Envía al bróker el precio, con sus impuestos y sus recibos. El bróker acepta, o pide otra franquicia, fecha, forma de pago o cobertura de las que admite cada compañía y recibe otra oferta sin esperar. La póliza se emite solo si acepta |
| [Preguntas](#se-decide-la-solicitud) | Contesta a «¿por qué ha llegado a mí?» o «¿qué falta?» con la cita de cada frase. No decide |
| [Datos que faltan](docs/manual.md#qué-pasa-si-falta-un-dato) | Se los pide solo al bróker y une su respuesta al expediente |
| [Siniestros y dinero](#se-paga-un-siniestro-y-se-cobra-una-prima) | Detecta fraude, paga sin repetir, exige dos firmas y concilia las primas con el banco |
| [Reparto y permisos](#cada-persona-lo-suyo) | Cada caso va a quien tiene límite suficiente y menos carga. Cada rol ve solo lo suyo, y cada sénior, el resumen de su área |
| [Reglas](#las-reglas-son-de-la-compañía) | Criterios, precios y ramos enteros se cambian con formularios, se evalúan y los aprueba otra persona. Cada compañía tiene los suyos |
| [Control de la IA](#la-ia-bajo-control) | Versiones, evaluación con casos de prueba, inspección aleatoria, presupuesto y Kill Switch |
| [Aprendizaje](#la-ia-bajo-control) | Lo que se corrige una y otra vez se convierte en un cambio pequeño, examinado y aprobado por otra persona |
| [Trazabilidad y privacidad](#todo-deja-rastro) | Historial de cada póliza, auditoría que no se puede cambiar, alertas, cifrado y derecho al olvido |

## Cómo funciona

El recorrido de cualquier envío. En morado, lo que puede usar IA; en azul, código; en amarillo, personas; en verde, configuración.

<img src="docs/diagramas/proceso.webp" alt="El recorrido de un envío, desde que lo manda el bróker hasta la póliza, el pago, el cobro o el rechazo" width="600">

El detalle, paso a paso y con la configuración que entra en cada uno: [suscripción](#suscripción), [siniestros](#siniestros), [pagos](#pagos)
y [los demás workflows](docs/workflows.md).

## Arrancar

Necesitas Docker con una versión reciente de Compose v2.

```bash
docker compose up --build
```

O `make up`, que hace lo mismo en segundo plano y vuelve cuando todo está listo. La primera vez descarga
imágenes y tarda unos minutos. Después abre <http://localhost:3000>.

| Qué | Dirección | Acceso |
| --- | --- | --- |
| Portal | <http://localhost:3000> | Usuario en la cabecera, sin contraseña |
| Temporal UI | <http://localhost:8233> | Descifra con la sesión del portal, según el rol |
| Jaeger, trazas de los servicios | <http://localhost:16686> | |
| Langfuse, llamadas a la IA (con `make langfuse`) | <http://localhost:3001> | `demo@aip.local` / `langfuse-dev-only` |
| MinIO | <http://localhost:9001> | `aipadmin` / `aipadmin-dev-only` |
| Gateway, Swagger | <http://localhost:8000/docs> | Token de `POST /login` en Auth |
| Auth, Swagger | <http://localhost:8001/docs> | |
| Codec Server y KMS, Swagger | <http://localhost:8002/docs> | |
| PAS, Swagger | <http://localhost:8003/docs> | |
| APIs de evaluación, Swagger | <http://localhost:8004/docs> | |
| Motor de fraude, Swagger | <http://localhost:8005/docs> | |
| Banco y ERP, Swagger | <http://localhost:8006/docs> | |

Si algo falla, o para copiar y recuperar los datos, mira [docs/runbooks.md](docs/runbooks.md).

## Así se ve

Capturas de la demo en marcha, con datos ficticios. Pulsa una imagen para ampliarla. Hay más en el [manual](docs/manual.md).

### Entra un envío

**Varios documentos en un correo.** Cada uno se clasifica, y cada dato dice de cuál sale. Aquí, dos vienen del cuestionario médico.

![Un expediente de Life con la lista de documentos y lo que aporta cada uno](docs/capturas/varios-documentos.webp)

| **Dos solicitudes en un correo**. Nadie las mezcla: cada área confirma su parte. | **Un correo sin referencia**. Se propone el expediente y lo une una persona. |
| --- | --- |
| ![Reparto propuesto para un correo con dos solicitudes](docs/capturas/repartir-documentos.webp) | ![Un correo que solo trae el DNI, con el expediente al que puede pertenecer](docs/capturas/correos-sin-asignar.webp) |
| **Correo suplantado**. Falla DMARC y no se crea ningún expediente. | **Prompt injection**. El PDF pide que lo aprueben. Lo decide una persona. |
| ![Aviso: correo rechazado, falla DMARC](docs/capturas/correo-suplantado.webp) | ![Texto malicioso en el PDF y avisos de posible prompt injection](docs/capturas/prompt-injection.webp) |

### Se decide la solicitud

**Lo que está claro se aprueba solo,** y el bróker recibe el precio. Al pulsar un dato se resalta su cita en el PDF, y consta quién responde de las reglas aplicadas.

![Expediente aprobado sin intervención, con la suma asegurada resaltada en el PDF](docs/capturas/auto-aprobado.webp)

| **Ciber**. Pasa por la misma pantalla, con sus propias consultas y su prima. | **Falta un dato**. La petición al bróker sale sola y no se puede aprobar sin la respuesta. |
| --- | --- |
| ![Solicitud de Ciber aprobada, con sus datos, sus consultas y su prima](docs/capturas/ciber.webp) | ![Expediente de Life que espera al bróker, con el dato que falta](docs/capturas/dato-que-falta.webp) |
| **Suplemento con mucho aumento**. Compara la póliza vigente con lo pedido. | **4 ojos**. Por encima de cierta suma hacen falta dos firmas de personas distintas. |
| ![Suma asegurada antes y después, con el cambio de prima](docs/capturas/suplemento-cambios.webp) | ![Decisión con dos firmas: una hecha y otra pendiente](docs/capturas/suscripcion-4-ojos.webp) |

**La póliza se emite solo si el bróker acepta.** Aquí ha preferido otra franquicia y ha recibido otra oferta. Contesta con sus palabras. También puede cambiar la fecha, el pago o una cobertura si las reglas lo admiten; con cualquier otra condición, o si no está claro, decide una persona.

<img src="docs/capturas/oferta.webp" alt="Segunda oferta a un bróker, con su prima, la franquicia que ha pedido y la oferta anterior" width="480">

**Las pólizas que vencen se revisan solas.** Se suman sus siniestros, se recalcula la prima y se propone renovar igual, cambiar condiciones o no renovar. Lo segundo y lo tercero los decide una persona, y nada
cambia hasta que el bróker acepta la oferta.

![Pantalla Renovaciones: cuatro pólizas que vencen, con sus siniestros, su prima y la propuesta](docs/capturas/renovaciones.webp)

**Si la tarifa no conoce la actividad, un agente la investiga.** Elige qué consultar de una lista cerrada; las reglas concluyen y ponen el precio.

<img src="docs/capturas/investigacion.webp" alt="Tres consultas del agente, cada una con su resultado y su motivo" width="480">

**Se le puede preguntar al expediente.** Una IA contesta con lo que consta en él y sus documentos. Cada frase lleva su cita, y la que no se puede comprobar no se enseña. No decide ni recomienda.

<img src="docs/capturas/preguntas.webp" alt="Respuesta a «¿Por qué ha llegado a mí?» y a «¿Cuál es el material de cubierta?», con la cita de cada frase" width="480">

### Se paga un siniestro y se cobra una prima

**Cinco partes con cinco finales:** pago en curso, a decidir, rechazado, SIU y pagado.

![Tabla de siniestros con el semáforo de fraude y el estado de cada uno](docs/capturas/siniestros.webp)

| **Factura duplicada**. El motor de fraude la reconoce y el siniestro va a SIU. | **Por encima del límite**. Laura aprueba hasta 5.000 €: este lo decide otra persona. |
| --- | --- |
| ![Siniestro derivado a SIU por una factura ya presentada](docs/capturas/siniestro-siu.webp) | ![Siniestro que supera el límite de quien lo mira, con quién puede aprobarlo](docs/capturas/limite-superado.webp) |

**Los pagos tienen tope diario y no se repiten.** El banco perdió una respuesta y el reintento no pagó dos veces.

![Órdenes de pago, tope diario y un reintento deduplicado](docs/capturas/pagos.webp)

| **4 ojos en pagos**. David no puede firmar dos veces. | **Primas**. Una con descuadre, otra en tránsito y otra cobrada. |
| --- | --- |
| ![Pago con dos firmas: David Soler ha firmado y falta otra persona](docs/capturas/pago-4-ojos.webp) | ![Cobro de primas con un descuadre, una en tránsito y una cobrada](docs/capturas/primas.webp) |

### Cada persona, lo suyo

**Resumen del área.** El sénior de suscripción, siniestros o Finanzas ve qué se retrasa, qué se decide sin intervención y por qué llega lo demás a una persona.

![Resumen de Suscripción: pendientes, plazos, expedientes cerrados por día, motivos y equipo](docs/capturas/resumen-suscripcion.webp)

**Equipo.** Hasta cuánto puede aprobar cada persona en cada área, y cuánta carga lleva.

![Límites de suscripción, siniestros y Finanzas, con la carga de cada suscriptor](docs/capturas/equipo.webp)

| **Reasignar**. Un sénior pasa un expediente a quien tenga menos carga. | **Rol sin acceso**. Gobierno IA supervisa los agentes, no a los clientes. |
| --- | --- |
| ![Formulario para reasignar un expediente, con el motivo](docs/capturas/reasignar.webp) | ![Alex Molina no tiene acceso a la pantalla Pólizas](docs/capturas/rol-sin-acceso.webp) |

**Usuarios.** El superusuario da de alta, cambia de perfil y borra. Un cambio vale al momento.

![Pantalla Usuarios: quién tiene acceso, con su perfil](docs/capturas/usuarios.webp)

### Las reglas son de la compañía

**Un ramo es una definición, no código.** Dice cómo se reconoce, qué se consulta fuera, qué criterios tiene y cómo se calcula la prima.
Property, Life y Ciber están hechos así.

![Reglas de Life: ficha del ramo, criterios en forma de frase y prima paso a paso](docs/capturas/reglas-life.webp)

| **Se cambian con formularios**. Cada criterio se lee como una frase. | **Un ramo nuevo, sin programar**. Aquí, Mascotas. |
| --- | --- |
| ![Editor de los criterios de Property](docs/capturas/reglas-editor.webp) | ![Editor de reglas con un ramo nuevo, Mascotas](docs/capturas/ramo-nuevo.webp) |
| **Se evalúan antes de aplicarse**. Decisiones y primas, antes y después, y qué expedientes cambiarían. | **La IA puede leer un manual y proponer**. Cada propuesta lleva su cita, y elige una persona. |
| ![Evaluación de unas reglas nuevas frente a las que rigen](docs/capturas/reglas-evaluacion.webp) | ![Dos reglas propuestas a partir de un manual, cada una con su cita](docs/capturas/reglas-manual.webp) |

**Se conecta con los sistemas de la compañía.** Una herramienta es un servicio suyo que contesta a una consulta, y un fichero que lo describe. Se programa aparte, con las
[instrucciones para su IA](herramientas/README.md), se comprueba con un comando y se usa en cualquier ramo. Aporta datos y no decide. Catastro está hecho así.

![Sección Herramientas de las reglas: a qué servicio se llama en Catastro, qué se le envía y qué contesta](docs/capturas/reglas-herramientas.webp)

**Habla con brókeres y otros sistemas.** Lo que se firma, se cobra o se paga sale cada noche en ficheros EIAC, comprobados antes, y al momento hacia los sistemas que se conecten. Un bróker puede mandar
solicitudes en su propio formato con un traductor que se programa aparte ([cómo](integraciones/README.md)). El envío a CIMA está simulado, y el XML no se ha validado con los esquemas oficiales.

![Pantalla Integraciones: movimientos pendientes y lotes EIAC por bróker, con su estado](docs/capturas/integraciones.webp)

**Cada campo dice cómo se lee.** Con qué otros nombres aparece, qué cuenta y qué no. Se prueba con un PDF antes de guardar, y no se aprueba si
el Golden Dataset se lee peor o si no ha podido probarlo.

| **Se explica en el propio campo**. Solo afecta a ese ramo. | **Se prueba al momento**. Lo que se leía, lo que se lee ahora y de qué frase sale. |
| --- | --- |
| ![Indicaciones de lectura de la facturación anual en el editor de Ciber](docs/capturas/reglas-indicaciones.webp) | ![Probar lectura: la facturación, que antes no se encontraba, con su cita](docs/capturas/reglas-probar-lectura.webp) |

### La IA, bajo control

**El prompt y el modelo de cada agente se cambian en el portal,** en local o en la nube y cada uno por separado. Cada cambio es un borrador que se evalúa y promociona otra persona.

![Formulario de un borrador en Gobierno IA, con el modelo, los umbrales y el prompt](docs/capturas/gobierno-prompt.webp)

**Se puede jugar con modelos que fallan.** Un modo de pruebas pone en cada agente un modelo simulado que inventa, se deja datos u obedece al documento, para ver qué control lo
detiene. También admite [modelos locales con Ollama](docs/manual.md#un-modelo-local-sin-claves), sin claves.

![Expediente de Life leído por el modelo «inventor»: los valores que no están en su cita quedan al 0 %, y arriba avisa el modo de pruebas](docs/capturas/modelo-inventor.webp)

**Lo que se corrige una y otra vez deja de fallar.** Al corregir un dato se dice por qué. Una IA junta los fallos iguales y propone un cambio pequeño, que se examina con documentos que no ha visto y aprueba otra persona.
Después se vigila si el dato se corrige menos, y el cambio se puede quitar. La pantalla trae correcciones de ejemplo ([cómo probarlo](docs/manual.md#aprender-de-lo-que-se-corrige)).

![Pantalla Aprendizaje: lo que la IA lee mal, el cambio que propone y su examen con cuatro documentos que no había visto](docs/capturas/aprendizaje.webp)

**Inspección aleatoria.** Una persona revisa una muestra de lo que se decidió solo, y se vigila la tasa de desacuerdo.

![Indicadores, Kill Switch y expedientes en la muestra](docs/capturas/calidad.webp)

| **Un borrador peligroso no se promociona**. Con la confianza mínima a 0 aprobaría casos que debía ver una persona. | **Kill Switch**. Property en pausa: sus casos van a la cola humana. |
| --- | --- |
| ![Borrador con la evaluación no superada y dos aprobaciones indebidas](docs/capturas/borrador-no-superado.webp) | ![Paneles de los agentes, con el de Property en pausa](docs/capturas/gobierno-kill-switch.webp) |

**Un caso raro se guarda como prueba.** Se ve el texto ya anonimizado antes de guardarlo. Las versiones siguientes tendrán que acertarlo.

![Texto anonimizado de un expediente, con lo sustituido marcado, antes de guardarlo](docs/capturas/golden-guardar.webp)

### Todo deja rastro

Al modelo no le llegan los datos con forma fija ni, con reglas y un detector local que no acierta siempre, los nombres y direcciones. Los datos de cada Expediente van cifrados, los de salud solo salen a proveedores autorizados y Gobierno IA puede repetir una llamada: `./seguros traza <expediente> <n> --repetir`.

**Historial de una póliza.** Todos sus pasos: automáticos, de una persona o de un tercero.

![Pantalla Pólizas con los pasos de una póliza, cada uno con su etiqueta](docs/capturas/historial-poliza.webp)

| **Auditoría**. Quién hizo qué, cuándo y en qué expediente, con el archivo inmutable debajo. | **Derecho al olvido**. Destruida la clave, el historial sigue ahí pero no se puede leer. |
| --- | --- |
| ![Registro de auditoría con fecha, actor, evento y detalles](docs/capturas/auditoria.webp) | ![Datos cifrados, ilegibles porque la clave se destruyó](docs/capturas/derecho-al-olvido.webp) |
| **Temporal**. Cada expediente es un proceso que se puede seguir paso a paso. | **Jaeger**. La misma solicitud, de servicio en servicio. |
| ![Línea de tiempo de un expediente en Temporal UI](docs/capturas/temporal.webp) | ![Traza de una solicitud a través de los servicios](docs/capturas/jaeger.webp) |

**Langfuse, opcional.** Cada llamada a la IA de un expediente, con su prompt y su respuesta, ya sin datos personales a la vista. Se arranca con `make langfuse`, en tu máquina y sin claves.

![Un siniestro en Langfuse: las llamadas de cada agente y, en la elegida, marcadores en lugar del nombre, el NIF y el IBAN](docs/capturas/langfuse.webp)

También [compara modelos](docs/manual.md#ver-las-llamadas-a-la-ia-en-langfuse) con los mismos documentos: `make comparar`. Los de la imagen son simulados, dos de ellos con defectos a propósito.

![Los mismos documentos leídos por tres modelos simulados, con sus aciertos lado a lado](docs/capturas/langfuse-comparar.webp)

**Alertas.** Una por situación, sin avisos repetidos.

![Alerta de un agente en pausa](docs/capturas/alertas.webp)

## Recorrido de 5 minutos

Todo se hace en el portal. Al elegir usuario en la cabecera, el menú y el simulador se quedan con lo que esa persona puede ver.
El panel **Simulador Demo**, a la derecha, hace de bróker, de firmante y de banco. Para verlo todo sin cambiar de usuario, elige
**Superusuario**: consulta todas las pantallas y gestiona los usuarios, pero no aprueba ni cambia nada más.

1. **Llega un correo.** Con Ana García, en «Correo de un bróker», deja `01_property_auto_aprobable.pdf` y pulsa
   **Enviar correo**. En la pestaña **Todos** aparece el expediente aprobado sin intervención, con la página y la cita de cada
   dato, y la oferta enviada. En **Contesta a**, elige el expediente, pulsa **Prefiere 500 € de franquicia** y envía: sale otra oferta con su precio.
   Acéptala igual y se emite la póliza. En «Firma externa (PAS)», pulsa **Firmar**.
2. **Un correo falso.** Marca **Suplantado** y envíalo otra vez: se rechaza y no se crea ningún expediente. Desmárcalo.
3. **La IA duda.** Envía `02_property_baja_confianza.pdf`. Se asigna a quien tenga menos carga: si no está en
   **Mi cola**, ábrelo en **Equipo** y entra como su responsable. Verás la frase ambigua resaltada en el PDF y los motivos. Pulsa **Corregir datos**, cambia la cubierta a «Hormigón», guarda y **Aprobar**.
4. **Control de calidad.** Marca **Forzar muestra QA** y lanza «Property auto-aprobable». Cambia a Carlos Ruiz, abre
   **Inspección aleatoria**, inspecciona el caso y registra una discrepancia: pasa a candidata del Golden Dataset.
5. **Siniestros.** Con Laura Medina, en **Claims y Finanzas**, lanza los cuatro: «pago automático» acaba pagado,
   «fraudulento» va a SIU por factura duplicada, «póliza sin firmar» se rechaza y «pago a 4 ojos» espera a Finanzas.
6. **4 ojos.** Con David Soler, en **Pagos**, abre la orden y firma. No puede firmar dos veces: pulsa **Elena Prat** y
   firma la segunda. Antes de lanzar otro «pago automático», prueba **Perder la próxima respuesta**: el banco
   cobra una sola vez aunque se reintente.
7. **Primas.** En **Primas**, lanza «Prima en tránsito» y pulsa **Confirmar** en «Banco»: el proceso despierta y
   actualiza el PAS. «Prima con descuadre» queda en manos de Finanzas.
8. **Kill Switch.** Con Alex Molina, en **Gobierno IA**, pausa Property. Alex no ve pólizas ni expedientes: cambia a Ana y lanza
   «Property auto-aprobable», que pasa a la cola humana sin llamar al agente. Lo reactiva Nuria Sanz, no quien lo pausó.

El [manual](docs/manual.md#más-recorridos) tiene nueve recorridos más: derecho al olvido, un PDF distinto, un correo sin PDF, datos que faltan, límites y otros.
Desde cualquier expediente, «Ver el historial en Temporal» abre el proceso paso a paso.

## Desde la terminal, o con una IA

`./seguros` hace lo mismo sin navegador. Responde en JSON y sale con 0 si el resultado es el esperado, así que sirve
igual para una persona, un script o un agente de IA. Solo necesita Docker.

```bash
./seguros correo data/samples/02_property_baja_confianza.pdf   # simular el correo de un bróker
./seguros cola                                                 # lo que espera a una persona, y a quién
./seguros ver SOL-2026-8800                                    # datos, citas, motivos y eventos
./seguros preguntar SOL-2026-8800 "¿Por qué ha llegado a mí?"     # contesta con citas y no decide
./seguros corregir SOL-2026-8800 cubierta=Hormigón
./seguros decidir SOL-2026-8800 aprobar
./seguros responder SOL-2026-8800 --texto "Aceptamos la oferta 1"   # sin su sí no se emite la póliza
./seguros historial POL-2026-1001
./seguros verificar                                            # los 40 casos contra su resultado esperado
```

Todos los comandos están en el [manual](docs/manual.md#probar-desde-la-terminal-o-con-una-ia). A una IA basta con pedírselo: [AGENTS.md](AGENTS.md) le
explica las normas del proyecto y cómo usar el CLI.

## Cómo está hecho

En verde, los controles; en morado, el modelo. En discontinuo, lo que faltaría para producción.

```mermaid
flowchart TB
  subgraph canales["Quién entra"]
    direction LR
    broker["Bróker<br/>correo, API, SFTP"]
    portal["Portal Next.js<br/>una vista por rol"]
    cli["./seguros<br/>terminal o IA"]
    broker ~~~ portal ~~~ cli
  end

  subgraph acceso["Acceso"]
    direction LR
    auth["Identidad<br/>JWT firmado, permisos<br/>leídos en cada petición"]
    gw["Gateway FastAPI<br/>remitente, tamaño y tipo<br/>de cada fichero"]
    limites["Autorizaciones<br/>límite por persona y ramo"]
    auth ~~~ gw ~~~ limites
  end

  subgraph proceso["Proceso"]
    direction LR
    temporal["Temporal<br/>un proceso por expediente<br/>historial cifrado, reintentos y plazos"]
    workers["Workers por cola<br/>ampliables por separado"]
    controles["Controles de dinero<br/>4 ojos, tope diario,<br/>clave de idempotencia"]
    temporal ~~~ workers ~~~ controles
  end

  subgraph ia["IA: propone"]
    direction LR
    freno["Kill Switch y<br/>presupuesto de tokens"]
    pii["Ocultar datos personales<br/>código y agente de Privacidad"]
    modelo["Modelo<br/>con proveedor de respaldo"]
    citas["Cita verificada<br/>y aviso de prompt injection"]
    freno --> pii --> modelo --> citas
  end

  subgraph decide["Código: decide"]
    direction LR
    motor["Motor de reglas<br/>sin IA"]
    externos["Sistemas simulados<br/>PAS, banco, fraude, evaluación"]
    motor ~~~ externos
  end

  subgraph versiones["Versionado: cada expediente conserva las versiones con que empezó"]
    direction LR
    vw["Workflows<br/>historiales repetidos<br/>en las pruebas"]
    va["Agentes<br/>modelo, prompt<br/>y umbrales"]
    vr["Reglas y ramos<br/>por compañía"]
    puerta["Evaluación con casos de prueba<br/>y aprobación de otra persona"]
    puerta --> va ~~~ vr ~~~ vw
    puerta --> vr
  end

  subgraph datos["Datos y cifrado"]
    direction LR
    kms["KMS y Codec<br/>AES-256, una clave por expediente<br/>sin la clave, lo cifrado no se lee"]
    docs[("MinIO<br/>documentos cifrados")]
    pg[("PostgreSQL<br/>expedientes, reglas<br/>y auditoría encadenada")]
    worm[("Archivo WORM<br/>no se puede cambiar<br/>en 365 días")]
    kms ~~~ docs ~~~ pg ~~~ worm
  end

  subgraph operar["Operación"]
    direction LR
    trazas["Trazas<br/>OpenTelemetry, Jaeger<br/>y Langfuse opcional<br/>cada llamada al modelo"]
    alertas["Alertas<br/>sin avisos repetidos"]
    qa["Control de calidad<br/>muestra y Shadow"]
    copia["Copia y restauración"]
    ci["CI<br/>pruebas, evaluaciones<br/>y especificaciones"]
    trazas ~~~ alertas ~~~ qa ~~~ copia ~~~ ci
  end

  falta["Pendiente para producción<br/>TLS interno, cifrado del resto de PostgreSQL, directorio de empresa, rotación de claves, permisos propios en Temporal, métricas, alta disponibilidad"]

  canales --> acceso --> proceso
  versiones -. "versión fijada" .-> proceso
  proceso -- "lo que el código no sabe leer" --> ia
  ia -- "datos con cita" --> decide
  decide -- "decisión y motivos" --> datos
  datos --> operar
  operar ~~~ falta

  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef mod fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef seg fill:#dcfce7,stroke:#15803d,color:#0b2e17
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef pend fill:#ffffff,stroke:#6b7280,color:#374151,stroke-dasharray:5 5
  class broker,portal,cli per
  class gw,temporal,workers,motor,externos,vw,va,vr,docs,pg,trazas,alertas,qa,copia,ci cod
  class modelo mod
  class auth,limites,controles,freno,pii,citas,puerta,kms,worm seg
  class falta pend
  classDef capa fill:#f8fafc,stroke:#94a3b8,color:#0f172a
  class canales,acceso,proceso,ia,decide,versiones,datos,operar capa
```

```
backend/aip/workflows    procesos de Temporal        backend/aip/rules      reglas deterministas
backend/aip/activities   llamadas a sistemas         backend/aip/llm        agente de extracción
backend/aip/services     gateway y mocks             backend/aip/prompts    prompts versionados
companias                reglas de cada compañía     docs/capturas          imágenes
frontend                 portal Next.js              openspec, docs         especificación y decisiones
scripts, e2e             CLI, demo y navegador       data                   PDF, SFTP y evidencias
```

- [Manual](docs/manual.md): lectura de documentos, reparto, usuarios, reglas por compañía, ampliar workers y usar un modelo real
- [Workflows](docs/workflows.md): los pasos de cada uno y de dónde sale su configuración
- [Mapa de funcionalidades](docs/feature-map.md), [personas](docs/personas.md), [glosario](docs/glossary.md) y [decisiones](docs/adr/)
- [Límites de seguridad](docs/security-boundaries.md) y [plan de implementación](IMPLEMENTATION_PLAN.md)

### Qué hace cada workflow

En azul, código; en morado, pasos que pueden usar IA; en amarillo, personas. Las flechas de puntos son la configuración:
en **verde**, la que se fija y no cambia aunque después se apruebe otra versión; en **rosa**, la que se lee en ese momento. En azul y redondeado, un sistema externo.
Bajo cada paso está el nombre de su función en `backend/aip`.

Los `.yaml`, y las carpetas como `pagos/`, son las reglas de cada compañía, en `companias/`. En [docs/workflows.md](docs/workflows.md) están también los Suplementos, las Renovaciones, el cobro de primas, cómo se lee un
documento, cómo se espera a una persona y quién puede cambiar cada configuración.

#### Suscripción

El mismo workflow para Property, Life, Ciber y cualquier ramo nuevo.

<img src="docs/diagramas/suscripcion.webp" alt="Los pasos de suscripción, con la configuración que entra en cada uno" width="600">

Una solicitud aprobada sale como oferta y la póliza se emite solo si el bróker la acepta. Si lo único que falta es un dato, se le pide. Desde qué suma firman dos personas lo dice `condiciones.yaml`.

#### Siniestros

<img src="docs/diagramas/siniestros.webp" alt="Los pasos de un siniestro, con la configuración que entra en cada uno" width="600">

Si la póliza no está firmada o en vigor, pero el número o la fecha se han leído con dudas, no se rechaza: lo ve una persona. Quien decide también puede rechazar o derivar a SIU.

#### Pagos

Sin IA en ningún paso.

<img src="docs/diagramas/pagos.webp" alt="Los pasos de un pago, con la configuración que entra en cada uno" width="600">

### Controles

| Comando | Qué comprueba |
| --- | --- |
| `make check` | Todo lo que pasa CI: estilo, tests, evals, especificaciones y compilación del portal |
| `make test` | Reglas, 4 ojos, idempotencia, Kill Switch, cifrado y workflows sobre un servidor de Temporal real |
| `make eval` | Los 25 casos del Golden Dataset, los 26 de lectura, los 11 de Investigación, los 43 de Clasificación y las 284 preguntas a los agentes de apoyo. Una aprobación indebida o un dato inventado lo bloquean |
| `make gates` | Rompe 22 reglas a propósito y exige que cada control lo detecte |
| `make demo` | Todos los flujos por API, sobre la plataforma arrancada |
| `make load` | 100 Expedientes a la vez: ritmo, colas, conexiones y que no se repiten pagos ni archivos |
| `make e2e` | El recorrido en un navegador, con capturas en `data/evidence` |
| `make comparar` | Los mismos documentos con varios modelos, para verlos en Langfuse. No aprueba nada |
| `make capturas` | Rehace las imágenes de este README y del manual, tras `make reset` y `make up` |
| `make diagramas` | Dibuja las imágenes de los diagramas de workflows a partir de `docs/diagramas/*.mmd` |

`make down` para la plataforma y `make reset` borra además sus datos.

### Funcionalidad nueva

El proyecto sigue los principios de [CalculatorApp](https://github.com/ndsrf/CalculatorApp). Cada funcionalidad tiene su
especificación en [openspec/specs](openspec/specs/) y cada escenario cita la prueba que lo demuestra. Para un cambio
nuevo, pide a tu agente que use la skill `grill-with-docs`: te entrevista, anota las respuestas en el glosario y las
decisiones, y deja una propuesta en `openspec/changes/`. El proceso completo está en [AGENTS.md](AGENTS.md).

## Qué es simulado

- **La IA.** Por defecto, un lector simulado hace de modelo: prueba el recorrido, no la calidad. Se puede [usar uno real](docs/manual.md#usar-un-modelo-real),
  local o con clave, pero no se ha probado con claves reales.
- **Los sistemas externos.** El banco, el PAS, la firma, el correo y el motor de fraude. Las cifras históricas del panel de calidad y las
  tarifas son ficticias.
- **La operación en producción.** No hay Kubernetes, mTLS ni métricas. La lista completa está en [lo que la demo no hace](docs/non-goals.md).

Es una demo: no la expongas a internet. Los puertos solo escuchan en `127.0.0.1` y las credenciales son de desarrollo.
