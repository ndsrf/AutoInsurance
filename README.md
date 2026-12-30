# AutoInsurance

Demo completa de una plataforma de seguros con agentes de IA. Recibe las solicitudes de los brókeres, lee sus documentos, decide lo que
está claro y lleva a la persona adecuada lo que no. Cubre suscripción, suplementos, siniestros, pagos y cobro de primas. Los sistemas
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
| [Suscripción](#se-decide-la-solicitud) | Property, Life y Ciber, y sus suplementos. Calcula la prima, consulta fuentes externas e investiga las actividades que la tarifa no conoce |
| [Datos que faltan](docs/manual.md#qué-pasa-si-falta-un-dato) | Se los pide solo al bróker y une su respuesta al expediente |
| [Siniestros y dinero](#se-paga-un-siniestro-y-se-cobra-una-prima) | Detecta fraude, paga sin repetir, exige dos firmas y concilia las primas con el banco |
| [Reparto y permisos](#cada-persona-lo-suyo) | Cada caso va a quien tiene límite suficiente y menos carga. Cada rol ve solo lo suyo, y cada sénior, el resumen de su área |
| [Reglas](#las-reglas-son-de-la-compañía) | Criterios, precios y ramos enteros se cambian con formularios, se evalúan y los aprueba otra persona. Cada compañía tiene los suyos |
| [Control de la IA](#la-ia-bajo-control) | Versiones, evaluación con casos de prueba, inspección aleatoria, presupuesto y Kill Switch |
| [Trazabilidad y privacidad](#todo-deja-rastro) | Historial de cada póliza, auditoría que no se puede cambiar, alertas, cifrado y derecho al olvido |

## Cómo funciona

El recorrido de cualquier envío. En morado, lo que puede usar IA; en azul, código; en amarillo, personas; en verde, configuración.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  entrada["Bróker<br/>correo · API · SFTP"] --> control{"¿De<br/>confianza?"}
  control -- No --> fuera["Se rechaza y<br/>no se abre nada"]
  control -- Sí --> clas["Separar el mensaje<br/>y clasificar cada<br/>documento"]
  clas -- "No se sabe<br/>de quién es" --> bandeja["Correos sin asignar<br/>elige una persona"]
  clas --> abrir["Abrir el expediente<br/>y fijar sus versiones"]
  bandeja --> abrir
  config(["Reglas de la compañía<br/>y agentes de IA"]) -.-> abrir
  abrir --> leer["Leer los datos,<br/>con página y cita"]
  leer --> completar["Consultar otras fuentes<br/>y entender las palabras<br/>del bróker"]
  completar --> reglas{"Aplicar<br/>las reglas"}
  reglas -- "Falta<br/>un dato" --> broker["Se pide<br/>al bróker"]
  broker -- Contesta --> persona
  reglas -- "Duda<br/>o límite" --> persona["Decide una persona<br/>con límite, o dos"]
  reglas -- "Claro" --> auto["Se resuelve<br/>solo"]
  persona --> fin["Póliza por firmar, pago,<br/>cobro o rechazo"]
  auto --> fin
  auto -. muestra .-> qa["Control de calidad:<br/>casos de prueba para<br/>las versiones nuevas"]
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  class clas,leer,completar ia
  class control,fuera,abrir,reglas,auto,fin cod
  class entrada,bandeja,broker,persona,qa per
  class config cfg
```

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

**Lo que está claro se aprueba solo.** Al pulsar un dato se resalta su cita en el PDF, y consta quién responde de las reglas aplicadas.

![Expediente aprobado sin intervención, con la suma asegurada resaltada en el PDF](docs/capturas/auto-aprobado.webp)

| **Ciber**. Pasa por la misma pantalla, con sus propias consultas y su prima. | **Falta un dato**. La petición al bróker sale sola y no se puede aprobar sin la respuesta. |
| --- | --- |
| ![Solicitud de Ciber aprobada, con sus datos, sus consultas y su prima](docs/capturas/ciber.webp) | ![Expediente de Life que espera al bróker, con el dato que falta](docs/capturas/dato-que-falta.webp) |
| **Suplemento con mucho aumento**. Compara la póliza vigente con lo pedido. | **4 ojos**. Por encima de cierta suma hacen falta dos firmas de personas distintas. |
| ![Suma asegurada antes y después, con el cambio de prima](docs/capturas/suplemento-cambios.webp) | ![Decisión con dos firmas: una hecha y otra pendiente](docs/capturas/suscripcion-4-ojos.webp) |

**Si la tarifa no conoce la actividad, un agente la investiga.** Elige qué consultar de una lista cerrada; las reglas concluyen y ponen el precio.

<img src="docs/capturas/investigacion.webp" alt="Tres consultas del agente, cada una con su resultado y su motivo" width="480">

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

**Alertas.** Una por situación, sin avisos repetidos.

![Alerta de un agente en pausa](docs/capturas/alertas.webp)

## Recorrido de 5 minutos

Todo se hace en el portal. Al elegir usuario en la cabecera, el menú y el simulador se quedan con lo que esa persona puede ver.
El panel **Simulador Demo**, a la derecha, hace de bróker, de firmante y de banco. Para verlo todo sin cambiar de usuario, elige
**Superusuario**: consulta todas las pantallas y gestiona los usuarios, pero no aprueba ni cambia nada más.

1. **Llega un correo.** Con Ana García, en «Correo de un bróker», deja `01_property_auto_aprobable.pdf` y pulsa
   **Enviar correo**. En la pestaña **Todos** aparece el expediente aprobado sin intervención, con la página y la cita de cada
   dato. En «Firma externa (PAS)», pulsa **Firmar**.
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
./seguros corregir SOL-2026-8800 cubierta=Hormigón
./seguros decidir SOL-2026-8800 aprobar
./seguros historial POL-2026-1001
./seguros verificar                                            # los 36 casos contra su resultado esperado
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
    trazas["Trazas<br/>OpenTelemetry y Jaeger<br/>cada llamada al modelo"]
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

Los `.yaml`, y las carpetas como `pagos/`, son las reglas de cada compañía, en `companias/`. En [docs/workflows.md](docs/workflows.md) están también los Suplementos, el cobro de primas, cómo se lee un
documento, cómo se espera a una persona y quién puede cambiar cada configuración.

#### Suscripción

El mismo workflow para Property, Life, Ciber y cualquier ramo nuevo.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente del ramo<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ c2(["campos.yaml<br/>+ modelo y prompt de<br/>los agentes de lectura"]) -.-> b["Leer la solicitud<br/>extract"]
  c2 ~~~ c3(["ramo.yaml<br/>qué fuentes consultar"]) -.-> c["Consultar las fuentes<br/>ask_lookups"]
  c3 ~~~ c4(["Agente de Encaje<br/>+ palabras de las reglas"]) -.-> e["Entender las palabras<br/>del bróker<br/>fit"]
  c4 ~~~ c5(["Agente de Investigación<br/>fuentes y máximos"]) -.-> g["Si la tarifa no conoce la<br/>actividad, investigarla<br/>investigate"]
  c5 ~~~ c6(["prima, criterios y<br/>condiciones .yaml<br/>+ confianza mínima<br/>del agente"]) -.-> h{"Prima y<br/>decisión<br/>underwrite"}
  c6 ~~~ v1(["Kill Switch"]) -.-> k["Todo claro:<br/>se resuelve solo"]
  v1 ~~~ v2(["Límite de cada<br/>persona en ese ramo"]) -.-> p["Decide una persona,<br/>o dos<br/>await_human"]
  a --> b --> c --> e --> g --> h
  h --> k
  h -- "Duda o límite" --> p
  k -- "En pausa" --> p
  p --> z["Póliza por firmar, o rechazo<br/>_issue · _reject"]
  k --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class b,e,g ia
  class a,c,h,k,z cod
  class p per
  class c1,c2,c3,c4,c5,c6 cfg
  class v1,v2 vivo
```

Si lo único que falta es un dato, se le pide solo al bróker. Desde qué suma firman dos personas lo dice `condiciones.yaml`.

#### Siniestros

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente de siniestros<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ c2(["Modelo y prompt de<br/>los agentes de lectura"]) -.-> b["Leer el parte<br/>y sus facturas<br/>extract"]
  c2 ~~~ s1(["PAS<br/>póliza contratada"]) -.-> c{"¿Firmada y<br/>en vigor?<br/>verify_policy"}
  s1 ~~~ c3(["Agente de Encaje<br/>+ tipos de siniestro<br/>de las reglas"]) -.-> e["Entender la causa<br/>del daño<br/>fit"]
  c3 ~~~ c4(["condiciones.yaml<br/>qué cubre cada daño<br/>+ suma y franquicia<br/>de la póliza"]) -.-> f["Cobertura e importe<br/>coverage"]
  c4 ~~~ s2(["Motor de fraude<br/>externo"]) -.-> g["Semáforo de fraude<br/>score_fraud"]
  s2 ~~~ c5(["condiciones y<br/>criterios .yaml<br/>+ confianza mínima<br/>del agente"]) -.-> h{"Decidir<br/>decide_claim"}
  c5 ~~~ v1(["Kill Switch"]) -.-> k["Todo claro:<br/>se aprueba solo"]
  v1 ~~~ v2(["Límite de cada<br/>persona en siniestros"]) -.-> p["Decide una persona<br/>await_human"]
  a --> b --> c
  c -- Sí --> e
  c -- No --> no["Rechazo"]
  e --> f --> g --> h
  h --> k
  h -- "Duda o límite" --> p
  h -- "Fraude rojo" --> siu["SIU"]
  k -- "En pausa" --> p
  k --> z["Lanzar el workflow de pago<br/>start_payout"]
  p -- "Aprueba" --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class b,e ia
  class s1,s2,c,a,f,g,h,k,z,no,siu cod
  class p per
  class c1,c2,c3,c4,c5 cfg
  class v1,v2 vivo
```

Si la póliza no está firmada o en vigor, pero el número o la fecha se han leído con dudas, no se rechaza: lo ve una persona. Quien decide también puede rechazar o derivar a SIU.

#### Pagos

Sin IA en ningún paso.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente de pagos<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ s1(["Banco y listas<br/>de sanciones"]) -.-> b{"¿Cuenta y<br/>siniestro<br/>correctos?<br/>validate_payout"}
  s1 ~~~ c2(["pagos/<br/>importe automático<br/>y criterios"]) -.-> c{"¿Puede<br/>salir solo?<br/>payout_reviews"}
  c2 ~~~ v1(["Kill Switch"]) -.-> k{"¿Agente<br/>en pausa?<br/>killed"}
  v1 ~~~ c3(["pagos/<br/>tope diario"]) -.-> d{"¿Cabe en el<br/>tope de hoy?<br/>reserve_daily_cap"}
  c3 ~~~ v2(["Kill Switch, otra vez"]) -.-> t["Transferir solo<br/>execute_transfer"]
  v2 ~~~ v3(["Límite de cada<br/>persona en pagos"]) -.-> p["Firman dos personas<br/>y se transfiere<br/>await_human"]
  a --> b
  b -- Sí --> c
  b -- No --> x["Pago<br/>bloqueado"]
  c -- Sí --> k
  k -- No --> d
  d -- Sí --> t
  c -- No --> p
  k -- Sí --> p
  d -- No --> p
  t -- "En pausa" --> p
  t --> z["Apuntar en el ERP y<br/>cerrar el siniestro<br/>post_erp_entry"]
  p -- "Aprueban" --> z
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class s1,a,b,x,c,k,d,t,z cod
  class p per
  class c1,c2,c3 cfg
  class v1,v2,v3 vivo
```

### Controles

| Comando | Qué comprueba |
| --- | --- |
| `make check` | Todo lo que pasa CI: estilo, tests, evals, especificaciones y compilación del portal |
| `make test` | Reglas, 4 ojos, idempotencia, Kill Switch, cifrado y workflows sobre un servidor de Temporal real |
| `make eval` | Los 25 casos del Golden Dataset, los 26 de lectura, los 11 de Investigación, los 43 de Clasificación y las 156 preguntas a los agentes de apoyo. Una aprobación indebida o un dato inventado lo bloquean |
| `make gates` | Rompe 22 reglas a propósito y exige que cada control lo detecte |
| `make demo` | Todos los flujos por API, sobre la plataforma arrancada |
| `make load` | 100 Expedientes a la vez: ritmo, colas, conexiones y que no se repiten pagos ni archivos |
| `make e2e` | El recorrido en un navegador, con capturas en `data/evidence` |
| `make capturas` | Rehace las imágenes de este README y del manual, tras `make reset` y `make up` |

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
