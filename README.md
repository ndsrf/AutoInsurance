# AutoInsurance

Demo completa de una plataforma de seguros con agentes de IA: suscripción, suplementos, siniestros con control
de fraude, pagos y conciliación de primas. Los procesos corren en Temporal, los sistemas externos son simulados
y todo funciona en tu máquina, sin claves ni configuración.

El principio que la ordena: **el modelo propone, el código determinista decide.**

![Un expediente en la cola de Ana García: frase dudosa resaltada en el PDF, motivos, decisión y simulador](docs/capturas/suscripcion-confianza-baja.webp)

La lectura de la cubierta es dudosa, así que el caso espera a una persona, con la frase resaltada y los motivos.
Hay más imágenes en [Así se ve](#así-se-ve).

Si algo falla, o para copiar y recuperar los datos, mira [docs/runbooks.md](docs/runbooks.md).

## Controles de empresa

- **Cuatro ojos** para promocionar un agente o cambiar las reglas (`carlos.qa` y `marta.senior`, por ejemplo) y para reactivar un
  agente (`admin.arch` y `nuria.gov`).
- **Límites por persona** en cada ramo, en siniestros, en pagos y en primas. Cada una aprueba hasta el suyo; con 0 no puede
  hacer nada en esa área, aunque sea sénior. Ver [Quién decide cada expediente](#quién-decide-cada-expediente).
- **Auditoría** que no se puede cambiar: `./seguros auditoria`.
- **Llamadas al modelo**: `./seguros traza <expediente>`. Las trazas de servicios, en Jaeger (`http://localhost:16686`).
- **Alertas** sin avisos repetidos: `/alerts` o `./seguros alertas`.
- **Copia y restauración**: `make backup` y `make restore DIR=...` ([runbooks](docs/runbooks.md)).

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
| MinIO | <http://localhost:9001> | `aipadmin` / `aipadmin-dev-only` |
| Gateway, Swagger | <http://localhost:8000/docs> | Token de `POST /login` en Auth |
| Auth, Swagger | <http://localhost:8001/docs> | |
| Codec Server y KMS, Swagger | <http://localhost:8002/docs> | |
| PAS, Swagger | <http://localhost:8003/docs> | |
| APIs de evaluación, Swagger | <http://localhost:8004/docs> | |
| Motor de fraude, Swagger | <http://localhost:8005/docs> | |
| Banco y ERP, Swagger | <http://localhost:8006/docs> | |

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
9. **Derecho al olvido.** Con Alex, en **Privacidad**, pulsa **Ver cifrado** en un caso y luego **Borrar datos** de ese cliente: el
   historial sigue ahí, pero nadie puede leerlo.

10. **Un PDF distinto.** Con Laura Medina, lanza «Siniestro en otro formato» y abre **Lecturas**: compara cada dato con el PDF,
   marca lo que esté mal y guarda. En «Probar un PDF» puedes subir uno tuyo sin crear ningún expediente.
11. **Un correo sin PDF.** Con Ana García, en «Correo de un bróker», elige Property en **Rellenar con un ejemplo**, cambia lo que
    quieras del texto y envíalo. Se abre un expediente con la cita de cada dato, y espera a que su responsable lo confirme.
12. **Qué ha pasado.** En **Pólizas**, elige una póliza: verás en orden todos sus pasos y si cada uno fue automático, de una
    persona o de un tercero. La misma lista aparece al abrir un siniestro, un pago o cualquier expediente.
13. **Un caso raro.** Con Carlos Ruiz, abre un expediente de Property y pulsa **Guardar en el Golden Dataset**. Di qué
    decisión debería salir, lee cómo queda sin datos personales y guárdalo. Está en **Inspección aleatoria**, y desde ahí se retira.
14. **Falta un dato.** Con Ana García, lanza «Life con un dato sin contestar» y abre la pestaña **Esperando**: la petición ya ha
    salido. En «Correo de un bróker», elige el expediente en **Contesta a**, escribe `Fumador: No` y envía: vuelve a la cola
    con la prima calculada, para que su responsable lo confirme.
15. **Cada uno con su límite.** Con Carlos Ruiz, lanza «Life fuera de la edad de contratación» y ábrelo en **Equipo**. Carlos es
    sénior, pero su límite en Life es 0: no puede decidir ni reasignar. Las reglas solo proponen rechazarlo. Entra como Marta Vidal
    y pásaselo a otra persona. Los límites están en la pantalla **Equipo**.
    Después, con Laura Medina, lanza «Siniestro a tramitador» y ábrelo: supera sus 5.000 €, así que lo aprueba Hugo Rivas.

16. **Un correo sin referencia.** Con Ana García, lanza «Life con un dato sin contestar» y copia su NIF. En «Correo de un bróker»,
    elige ese mismo bróker, sin PDF, y escribe `Sobre el cliente con DNI …, ya os llamo`: no trae el dato, así que queda en
    **Correos sin asignar**. Escribe otro con `Fumador: No` y se une solo.
17. **Varios documentos.** Con Ana García, envía `19_life_con_cuestionario.pdf`: el simulador le añade el cuestionario médico y las
    condiciones generales. En el expediente, bajo el PDF, está lo que aporta cada uno. Después, como **Superusuario**, envíalo otra vez
    añadiendo `06_claim_normal.pdf`: son dos solicitudes, así que Ana y Laura confirman su parte en **Correos sin asignar**.

Desde cualquier expediente, «Ver el historial en Temporal» abre el proceso paso a paso.

## Así se ve

Capturas de la demo en marcha, con datos ficticios. Pulsa una imagen para ampliarla.

### Cada persona, su panel

**Ana García, suscriptora.** Un caso aprobado sin intervención. Al pulsar un dato se resalta su cita en el PDF.

![Expediente auto-aprobado con la suma asegurada resaltada en el PDF](docs/capturas/auto-aprobado.webp)

**Carlos Ruiz, suscriptor sénior y QA.** Revisa una muestra de lo que se decidió solo y vigila la tasa de desacuerdo.

![Inspección aleatoria: indicadores, Kill Switch y expedientes en la muestra](docs/capturas/calidad.webp)

**Laura Medina, tramitadora de siniestros.** Cinco partes con cinco finales: a decidir, pago en curso, rechazado, SIU y pagado.

![Tabla de siniestros con el semáforo de fraude y el estado de cada uno](docs/capturas/siniestros.webp)

**David Soler y Elena Prat, Finanzas.** Los pagos, con su tope diario. El banco perdió una respuesta y el reintento no pagó
dos veces.

![Órdenes de pago, tope diario y un reintento deduplicado](docs/capturas/pagos.webp)

Y las primas: una con descuadre, otra en tránsito y otra cobrada.

![Cobro de primas con un descuadre de 150 euros, una en tránsito y una cobrada](docs/capturas/primas.webp)

**Alex Molina, Gobierno IA.** Versiones, consumo y Kill Switch de cada agente. Aquí Property está en pausa.

![Paneles de los agentes, con el de Property en pausa](docs/capturas/gobierno-kill-switch.webp)

**Superusuario.** Ve todas las pantallas, maneja el simulador y gestiona los usuarios, pero no aprueba ni cambia nada más.

![Menú completo del superusuario, con la marca «No decide» y un expediente abierto](docs/capturas/superusuario.webp)

### Lo que se rechaza o se desvía

| **Correo suplantado**. Falla DMARC y no se crea ningún expediente. | **Remitente desconocido**. Solo entran los brókeres registrados. |
| --- | --- |
| ![Aviso: correo rechazado, falla DMARC](docs/capturas/correo-suplantado.webp) | ![Aviso: el remitente no es un bróker registrado](docs/capturas/remitente-desconocido.webp) |
| **Prompt injection**. El PDF pide que lo aprueben. Lo decide una persona. | **Fuera de apetito**. Una regla rechaza la actividad excluida. |
| ![Texto malicioso en el PDF y tres avisos de posible prompt injection](docs/capturas/prompt-injection.webp) | ![Solicitud de una pirotecnia rechazada automáticamente](docs/capturas/fuera-de-apetito.webp) |
| **Factura duplicada**. El motor de fraude la reconoce y el siniestro va a SIU. | **Póliza sin firmar**. El PAS dice que no está en vigor y se rechaza. |
| ![Siniestro derivado a SIU por una factura ya presentada](docs/capturas/siniestro-siu.webp) | ![Siniestro rechazado porque la póliza está sin firmar](docs/capturas/poliza-sin-firmar.webp) |

### Lo que una persona no puede saltarse

| **Rechazar sin explicar**. La justificación es obligatoria. | **Rol sin acceso**. Alex no tiene Pólizas en su menú y, si escribe la dirección, no entra. |
| --- | --- |
| ![Aviso: la justificación es obligatoria](docs/capturas/rechazo-sin-justificar.webp) | ![Alex Molina no tiene acceso a la pantalla Pólizas](docs/capturas/rol-sin-acceso.webp) |
| **4 ojos en suscripción**. Ana ya ha firmado y falta otra persona. | **4 ojos en pagos**. David no puede firmar dos veces: falta Elena. |
| ![Decisión con dos firmas: Ana García ha firmado y falta Carlos Ruiz](docs/capturas/suscripcion-4-ojos.webp) | ![Pago con dos firmas: David Soler ha firmado y falta Elena Prat](docs/capturas/pago-4-ojos.webp) |
| **Suplemento con mucho aumento**. Compara la póliza vigente con lo pedido. | **Kill Switch**. Con el agente en pausa, el caso llega sin leer y no se aprueba hasta completar los datos. |
| ![Suma asegurada antes y después, con el cambio de prima](docs/capturas/suplemento-cambios.webp) | ![Expediente en la cola humana porque el agente está en pausa](docs/capturas/kill-switch-cola.webp) |

### Aprender de un caso raro

**Carlos guarda un expediente como caso de prueba.** Ve el texto ya anonimizado, oculta lo que falte y sabe si la versión
activa lo acierta. Desde entonces, las versiones nuevas del agente y de las reglas se evalúan también con él.

<img src="docs/capturas/golden-guardar.webp" alt="Formulario para guardar un caso, con el texto anonimizado y el aviso de que la versión activa lo falla" width="400">

### Cambiar las reglas sin tocar código

**Las reglas se cambian con formularios y se prueban antes de guardar.** Son de la compañía, no del programa: criterios, fórmula de la
prima, límites y datos que se piden.

![Editor de reglas de Property, con los criterios en forma de frase](docs/capturas/reglas-editor.webp)

**La evaluación compara lo nuevo con lo que rige.** Enseña cada decisión y cada prima antes y después, y cuántos expedientes recientes
cambiarían. Después lo aprueba otra persona.

![Evaluación de v6 frente a v5](docs/capturas/reglas-evaluacion.webp)

**La IA puede leer un manual y proponer reglas.** Cada propuesta lleva la frase de la que sale, y una persona elige.

![Dos reglas propuestas a partir de un manual, cada una con su cita](docs/capturas/reglas-manual.webp)

**Un ramo nuevo también se crea con formularios.** Se dice cómo se reconoce, qué se consulta fuera, qué se pregunta y cómo se calcula la
prima, sin programar.

![Editor de reglas con un ramo nuevo, Mascotas](docs/capturas/ramo-nuevo.webp)

**Todos los ramos están hechos así,** también Property y Life. Las solicitudes de Ciber pasan por la misma pantalla que las demás.

![Solicitud de Ciber aprobada, con sus datos, sus consultas y su prima](docs/capturas/ciber.webp)

### Pedir lo que falta

**Un dato que falta se pide al bróker, no se supone.** La solicitud no dice si la persona fuma: la petición sale sola, con la
referencia, y no hay prima ni se puede aprobar hasta tener la respuesta.

![Expediente de Life que espera al bróker, con el dato que falta y la petición enviada](docs/capturas/dato-que-falta.webp)

**Si el documento ya lo dice, no se pide.** La casilla de fumador no está, pero otra frase habla del tabaco: Ana la ve resaltada
y decide.

![Frase sobre el tabaco resaltada en el PDF y el dato de fumador por completar](docs/capturas/dato-en-otro-sitio.webp)

### Gobierno y trazabilidad

**Un borrador peligroso no se promociona.** Con la confianza mínima a 0 aprobaría una oficina que debía ver una persona.

![Borrador v2 con la evaluación no superada y una aprobación indebida](docs/capturas/borrador-no-superado.webp)

**Derecho al olvido.** Destruida la clave, el historial sigue ahí pero no se puede leer.

![Datos cifrados en Temporal, ilegibles porque la clave se destruyó](docs/capturas/derecho-al-olvido.webp)

**Historial de una póliza.** Todos sus pasos: automáticos, de una persona o de un tercero.

![Pantalla Pólizas con los pasos de una póliza, cada uno con su etiqueta](docs/capturas/historial-poliza.webp)

**Auditoría.** Quién hizo qué, cuándo y en qué expediente.

![Registro de auditoría con fecha, actor, evento y detalles](docs/capturas/auditoria.webp)

**Temporal.** Cada expediente es un proceso que se puede seguir paso a paso.

![Línea de tiempo de un expediente en Temporal UI](docs/capturas/temporal.webp)

## Probar desde la terminal, o con una IA

`./seguros` hace lo mismo sin navegador. Responde en JSON y sale con 0 si el resultado es el esperado, así que sirve
igual para una persona, un script o un agente de IA. Solo necesita Docker.

```bash
# Simular el correo de un bróker, con un PDF de ejemplo o con uno tuyo
./seguros remitentes
./seguros correo data/samples/01_property_auto_aprobable.pdf --de produccion@nortebrokers.example
./seguros correo data/samples/07_claim_fraudulento.pdf
./seguros correo data/samples/20_claim_con_factura.pdf data/samples/20b_factura.pdf   # varios documentos
./seguros correo --ejemplo LIFE                                            # sin PDF, con un texto ya escrito
./seguros correo --asunto "Seguro de vida" --texto "Tomador: Eva Gil. Edad: 41. Fumador: No"
./seguros correo data/samples/01_property_auto_aprobable.pdf --suplantado   # se rechaza

# Lanzar cualquier caso y seguirlo
./seguros escenarios
./seguros lanzar property_low_confidence --canal SFTP
./seguros cola
./seguros ver SOL-2026-8800
./seguros historial POL-2026-1001   # qué fue automático, qué hizo una persona y qué un tercero
./seguros guardar-caso SOL-2026-8800 --titulo "Cuestionario en inglés" --tipo MEDICAL --documento 1   # qué era de verdad
./seguros versiones      # qué versiones de workflow quedan con Expedientes abiertos

# Ver qué se entiende de un PDF y revisar las lecturas
./seguros leer data/samples/11_property_escaneada.pdf      # no abre ningún expediente
./seguros lecturas
./seguros revisar-lectura CLM-2026-8801 --mal importe="400,00 EUR"

# Hacer de persona, de firmante y de banco
./seguros corregir SOL-2026-8800 cubierta=Hormigón
./seguros decidir SOL-2026-8800 aprobar --prima 14000 --motivo "Recargo por actividad"
./seguros decidir SOL-2026-8800 pedir-informacion --datos cubierta
./seguros correos                              # los que esperan a que alguien diga de qué expediente son
./seguros asignar-correo MAIL-101 --a SOL-2026-8800   # o --nuevo LIFE, o --descartar "Motivo"
./seguros ver-correo MAIL-102                  # documentos de un envío con varias solicitudes
./seguros asignar-correo MAIL-102 --repartir   # confirma el reparto propuesto; o escríbelo: LIFE=0,2 SOL-2026-8800=1
./seguros responder SOL-2026-8800 --texto "Material de cubierta: Hormigón"   # o --completa, o --pdf
./seguros pendiente
./seguros firmar POL-2026-8800
./seguros agente pausar property-uw-agent

# Comprobar los 36 casos contra su resultado esperado
./seguros verificar
```

Los PDF de ejemplo se crean en `data/samples` al arrancar. También puedes copiar uno en `data/sftp/BRK-ATLAS/`: el
vigilante lo recoge como si llegara por SFTP. Una carpeta es un solo envío. Tus propios PDF se leerán a medias mientras uses el
lector simulado: ver [Cómo se lee un PDF](#cómo-se-lee-un-pdf). Si envías dos veces el mismo parte, el motor de fraude detecta la factura repetida.

Para una IA basta con pedírselo: [AGENTS.md](AGENTS.md) le explica las normas del proyecto y cómo usar el CLI.

## Cómo se lee un PDF

| Lo que llega | Quién lo lee | Qué pasa después |
| --- | --- | --- |
| Formato conocido | El código, sin IA | Sigue solo si las reglas lo permiten |
| Formato conocido que ha cambiado | La IA | Una persona confirma. El motivo dice qué falta o qué es nuevo |
| Otro formato | La IA | Una persona confirma |
| Escaneado, o con letras ilegibles | OCR local y después la IA | Una persona confirma |
| Un correo sin PDF | La IA, a partir del texto | Una persona confirma |

Si el correo de una solicitud nueva trae un PDF, se lee el PDF y el texto del correo no se tiene en cuenta.

El código solo da por conocido un documento si encaja entero: una etiqueta de más, un renglón nuevo o un importe
ambiguo bastan para que pase a la IA y a una persona.

La pantalla **Lecturas** enseña cada PDF junto a lo que se entendió. Al revisarlas se ve cuánto se acierta con cada bróker y
formato, y qué etiquetas han cambiado. Si un formato nuevo se repite, se añade a `backend/aip/documents/formats.py` y desde
entonces se lee sin IA.

![Pantalla Lecturas con un siniestro en otro formato: el PDF junto a los datos leídos](docs/capturas/lecturas.webp)

Los formatos conocidos son los de los PDF de ejemplo. Sin claves, la IA es un lector simulado que solo entiende las variantes de
la demo; no se ha medido el acierto de un modelo real. El OCR lee texto impreso, hasta 12 páginas por documento.

![Un correo escrito en el simulador, abierto como expediente con la cita resaltada](docs/capturas/correo-sin-pdf.webp)

### Qué es cada documento

Antes de leer nada hay que saber qué ha llegado. Un formato conocido lo reconoce el código. Todo lo demás lo clasifica una IA aparte, que elige de una
lista cerrada (cada tipo de solicitud, documento médico, informe, factura, sin datos u otro) y da su confianza, una cita y el motivo.

| Qué pasa | Qué se hace |
| --- | --- |
| La IA está segura y su cita está en el documento | Se acepta el tipo |
| Duda, no lo sabe o contradice un título de documento médico | Queda «Sin reconocer» y lo mira una persona |
| No responde, o está en pausa | Se usan las palabras del documento, como reserva, y lo mira una persona |

Al abrir un documento se ve quién lo clasificó, con qué versión y por qué. Si se equivocó, un sénior pulsa **Corregir el tipo de un documento** y lo
guarda sin datos personales: las versiones siguientes tendrán que acertarlo.

![Un borrador de la Clasificación evaluado tipo a tipo frente a la versión activa](docs/capturas/clasificacion-por-tipo.webp)

Se examina con 39 documentos ficticios. Una versión que acierte menos que la activa en un solo tipo, o que falle un documento médico, no se puede promocionar.
Con la IA simulada eso prueba el recorrido, no un modelo. Ver [ADR 013](docs/adr/013-clasificacion-con-ia.md).

### Varios documentos en un envío

Un correo, una llamada a la API o una carpeta de SFTP pueden traer hasta 10 documentos (PDF, PNG o JPEG), con 100 páginas y 40 MB en
total. Se buscan los datos en todos, y cada dato dice de qué documento sale.

| Lo que llega con la solicitud | Qué se hace |
| --- | --- |
| Cuestionario médico, informe o algo sin reconocer | Rellena lo que falte y lo mira siempre una persona |
| Factura de un siniestro | Se compara con el parte. Si el número y el importe coinciden, no frena el pago |
| Condiciones generales, un logotipo | Se guarda como «Sin datos» y no se envía a la IA |
| Un dato que contradice a la solicitud | Se enseñan los dos y elige una persona |
| Otra solicitud distinta | No se abre nada: va a **Correos sin asignar** con un reparto propuesto, y cada área confirma lo suyo |

![Un expediente de Life con la lista de documentos y lo que aporta cada uno](docs/capturas/varios-documentos.webp)

![Reparto propuesto para un correo con dos solicitudes, visto por suscripción](docs/capturas/repartir-documentos.webp)

Si un fichero está dañado o no se admite, se rechaza el envío entero y el aviso dice cuál es. Ver
[ADR 010](docs/adr/010-varios-documentos-por-envio.md).

### Dos pasos de IA, cada uno a su ritmo

1. **Ingesta**: localiza en el documento o en el correo el fragmento donde está cada dato. Es una para todos los ramos.
2. **Interpretación**: dice qué vale cada dato a partir de esos fragmentos. Hay una por tipo de solicitud.

En **Gobierno IA**, cada paso tiene su modelo, su prompt y sus versiones. Se crea un borrador de uno, se evalúa junto al otro tal
como está en marcha y lo promociona otra persona. Los expedientes abiertos siguen con la pareja con la que empezaron.

### El Golden Dataset de lectura

Son 19 documentos y correos con los datos que hay que sacar de cada uno: formato conocido, formato cambiado, logo y tabla, carta,
escaneado y correo sin PDF. Una versión que acierte menos que la activa en cualquiera de los seis, o que dé un valor que no está, no se
puede promocionar. El informe dice si el dato se perdió en la Ingesta o en la Interpretación.

![Un borrador de la Ingesta evaluado formato a formato frente a la versión activa](docs/capturas/ingesta-por-formato.webp)

Los ficheros y [cómo añadir uno](backend/aip/evals/reading_dataset/README.md) están en `backend/aip/evals/reading_dataset`.
Con el lector simulado esto prueba el recorrido, no un modelo: para comparar modelos hace falta una clave.

## Qué pasa si la tarifa no conoce la actividad

Con «Espacio de coworking» no hay tasa. En vez de aplicar una genérica, un agente averigua a qué se dedica la empresa:

1. Elige una consulta de una lista cerrada: registro mercantil, catálogo de actividades, ficha CNAE o última inspección.
2. El workflow comprueba que la tiene permitida, la hace y le devuelve el resultado. El agente pide otra o termina.
3. Las reglas concluyen. Si el registro y el catálogo coinciden en un código con tasa y sin peligros, la prima se calcula y sigue sola.

En cualquier otro caso decide una persona, que ve qué se consultó, por qué y qué contestó cada fuente. También si se agotan los
máximos: 8 consultas, 20.000 tokens o 5 minutos. El agente no pone precio, y si deja algo sin mirar el expediente no se aprueba solo.

Pruébalo con «Property con actividad fuera de la tarifa» y «Property con actividad rara y peligrosa». Las fuentes son simuladas.

Para cambiar el modelo, el prompt o los máximos de este agente, crea un borrador en **Gobierno IA**. Se examina con 11 actividades
raras: se bloquea si aprueba algo que debía ver una persona, si se salta consultas necesarias o si agota un máximo. Con el agente
simulado esto prueba el recorrido, no un modelo.

## Qué pasa si falta un dato

| Qué se encuentra | Qué se hace |
| --- | --- |
| El dato no está, o la casilla está vacía, y no hay ninguna otra duda | La petición al bróker sale sola, con todo lo que falta en un mensaje |
| Hay una pista en el documento, una página sin leer o cualquier otra duda | Lo mira una persona, que lo completa o elige qué pedir |

El bróker no tiene usuario. Contesta por correo con la referencia, con una frase, uno o varios documentos o la solicitud entera, y todo
se une al mismo expediente. También sirve por SFTP, con la referencia en el nombre del fichero, y por la API de documentos. Si
llama por teléfono, una persona escribe el dato en «Datos que faltan».

Si se olvida de la referencia, se busca entre los expedientes abiertos de ese bróker por el DNI o NIF y por su propia referencia:

| El correo | Qué pasa |
| --- | --- |
| Coincide con uno solo, que esperaba justo ese dato | Se une, y el expediente anota por qué |
| Coincide con varios, o con uno que no esperaba ese dato | Va a **Correos sin asignar**, con los posibles, y elige una persona |
| No coincide con ninguno, pero es una solicitud | Abre un expediente nuevo |
| Trae dos solicitudes distintas | Va a **Correos sin asignar**, con un reparto propuesto |
| No coincide y no se reconoce | Va a **Correos sin asignar** |

![Un correo que solo trae el DNI, con el expediente al que puede pertenecer](docs/capturas/correos-sin-asignar.webp)

La referencia del expediente (`SOL`, `SUP`, `CLM` o `PRI`) la crea la aplicación. Si el bróker manda la suya, se guarda también. Al
emitir la póliza, el PAS le da dos: la externa (`POL-…`), que ven el cliente y el bróker, y una interna (`PAS-…`).

![Una póliza con su referencia externa y la interna del PAS](docs/capturas/referencias-de-la-poliza.webp)

- Lo que dice una respuesta lo confirma siempre una persona. Si contradice un dato fiable, tiene que elegir cuál vale.
- El plazo es de 5 días. Se cambia en **Gobierno IA**, en los umbrales de cada agente. Si vence, el expediente vuelve a la cola.
- La petición automática es solo para solicitudes de Property y Life. En los demás casos la envía una persona.

Los correos no salen de la demo: se leen y se contestan desde el simulador o con `./seguros responder`.

## Quién decide cada expediente

Los expedientes de Property, Life y Suplementos que necesitan a una persona se reparten solos. Van a quien esté disponible, tenga
límite suficiente en el ramo y lleve menos carga. La carga cuenta la dificultad y lo cerca que está el plazo.

| Persona de la demo | Property | Life |
| --- | --- | --- |
| Ana García | 5.000.000 € | 500.000 € |
| Carlos Ruiz, sénior | 25.000.000 € | 0 |
| Marta Vidal, sénior | 25.000.000 € | 5.000.000 € |
| Lucía Ferrer, sénior de Life | 0 | 5.000.000 € |

![Pantalla Equipo: límites de suscripción, siniestros y Finanzas, con la carga y la disponibilidad de cada suscriptor](docs/capturas/equipo.webp)

En siniestros y Finanzas no hay reparto: la cola es de todo el equipo, y aprueba quien tenga límite para el importe.

| Persona de la demo | Siniestros | Pagos | Primas |
| --- | --- | --- | --- |
| Laura Medina | 5.000 € | | |
| Hugo Rivas | 250.000 € | | |
| David Soler | | 10.000 € | 5.000 € |
| Elena Prat | | 250.000 € | 100.000 € |
| Sergio Lago | | 250.000 € | 0 |
| Rosa Campos, sénior | 250.000 € | | |
| Pablo Rey, sénior | | 250.000 € | 100.000 € |

- En siniestros cuenta lo que se va a pagar. En un pago, cada una de las dos firmas tiene que cubrir el importe entero. En una prima,
  la mayor cantidad entre la esperada y la recibida.
- En suscripción solo decide su responsable, y su límite tiene que cubrir la suma entera. Si hacen falta dos firmas, la segunda va a otra persona
  cuyo límite también la cubra.
- El límite se comprueba al decidir. Si se cambia, vale al momento, también para lo que ya estaba asignado.
- Un sénior reasigna solo en los ramos en los que tiene límite. Si nadie puede llevar un expediente, queda sin asignar.
- Los límites los cambia Gobierno IA (`admin.arch`) con un motivo. Nadie cambia el suyo.
- Lo que se aprueba solo consta como Sistema, con la versión de las reglas y la persona que responde de ellas. En Life nada se
  rechaza sin una persona.

```bash
./seguros equipo
./seguros equipo limite ana.underwriter LIFE 0 --motivo "Cambia de equipo"
./seguros equipo limite laura.claims CLAIM 10000 --motivo "Ascenso"
./seguros equipo disponible ana.underwriter no
./seguros reasignar SOL-2026-8800 --a marta.senior --motivo "Vacaciones"
```

Ver [ADR 007](docs/adr/007-reparto-y-autorizaciones.md).

## Añadir, editar y borrar usuarios

Entra como **Superusuario** y abre **Usuarios**. Cada persona tiene un perfil: suscripción, siniestros o Finanzas, cada una también
sénior, Gobierno IA o superusuario.

![Pantalla Usuarios: quién tiene acceso, con su perfil](docs/capturas/usuarios.webp)

- Una persona nueva puede entrar enseguida, pero no aprueba nada hasta que Gobierno IA le fija un límite en **Equipo**.
- Un cambio de perfil o un borrado vale al momento, también si la persona tiene la sesión abierta.
- Borrar quita el acceso, no el rastro: lo que hizo sigue a su nombre, y **Recuperar** la devuelve con sus límites.
- No se borra a quien tiene expedientes pendientes: antes, un sénior los reasigna. Nadie se borra a sí mismo.
- Todo queda en la auditoría.

```bash
./seguros usuarios
./seguros usuarios crear irene.gil --nombre "Irene Gil" --puesto "Suscriptora" --perfil underwriter
./seguros usuarios editar irene.gil --perfil claims_handler
./seguros usuarios borrar irene.gil
./seguros usuarios recuperar irene.gil
```

Ver [ADR 012](docs/adr/012-gestion-de-usuarios.md).

## Ampliar cuando hay más trabajo

Cada tipo de worker es un contenedor aparte y Temporal reparte las tareas entre sus copias. Para añadir copias basta con
arrancarlas, sin tocar código:

```bash
docker compose up -d --scale worker-workflows=2 --scale worker-core=2   # ampliar
docker compose up -d --scale worker-workflows=1 --scale worker-core=1   # reducir
```

El comando deja en una copia los workers que no nombres, y `make up` los deja todos en una.

**Qué ampliar.** Amplía un worker si se cumplen las dos cosas: su cola crece y su CPU está cerca del 100 % de un núcleo.
`make load` envía 100 Expedientes y dice la cola máxima de cada Task Queue; tarda de uno a cuatro minutos.
`docker stats` enseña la CPU.

| Task Queue | Worker |
| --- | --- |
| `tq-workflows` | `worker-workflows` |
| `tq-ingestion` | `worker-core` |
| `tq-llm-agents` | `worker-llm` |
| `tq-internal-apis`, `tq-claims-fraud` | `worker-internal` |
| `tq-pas-sync` | `worker-pas` |
| `tq-finance-payouts` | `worker-finance` |

Para ver una cola concreta con la plataforma en marcha:

```bash
docker compose exec temporal temporal task-queue describe --address temporal:7233 -n claims -t tq-llm-agents
```

**Lo que se mantiene con varias copias.** El tope diario de pagos se controla con un bloqueo en la base de datos y cada
transferencia lleva su clave de idempotencia. `archiver`, que guarda los historiales cerrados, también admite copias:
se reparten los Expedientes. `make load` comprueba las tres cosas y sale con 1 si alguna falla.

**Hasta dónde llega.** Medido con el lector simulado en una máquina de 4 núcleos:

- **El techo lo ponen Temporal y PostgreSQL.** Salen entre 100 y 145 Expedientes por minuto, sin mejora clara
  con dos o tres copias de `worker-workflows` y `worker-core`. Las copias reducen su cola, pero no suben el ritmo, porque
  cada worker usa de media menos de medio núcleo. Para pasar de ahí hace falta una máquina mayor o llevar Temporal y PostgreSQL a otra.
- **`worker-llm` rara vez necesita copias.** Casi todo su tiempo es espera, y cada copia atiende 100 lecturas a la vez por
  namespace. Con respuestas simuladas de 10 segundos, una copia y cuatro dieron el mismo ritmo. Con un modelo real
  mandarán los límites de tu proveedor.
- **Conexiones.** PostgreSQL admite 300. Cada copia de `worker-core`, `worker-llm`, `worker-finance` y `archiver` abre hasta 5
  (`DB_POOL_SIZE`); los demás workers, ninguna. Caben unas 35 copias. Para más, sube `max_connections` en
  `docker-compose.yml` o pon un pooler.
- **Reintentos lentos.** Con Temporal saturado, algún Expediente suelto puede tardar más de tres minutos: su lectura se
  pierde y se repite cuando vence el plazo. No se pierde el Expediente.
- **Es manual y en una sola máquina.** En producción lo habitual sería Kubernetes con KEDA, que añade y quita workers según
  la cola de Temporal. La demo no lo incluye.

## Las reglas de cada compañía

Los criterios, la fórmula de la prima, los límites y las preguntas al bróker están en [`companias/`](companias/), no en el código. Hay
dos compañías ficticias. La misma oficina de 900.000 EUR se aprueba sola en la A y espera a una persona en la B. La B también pregunta a los
restaurantes si su cocina es de gas, y no se lo pregunta a nadie más.

Cada instalación es de una compañía. Para probar la otra, usa otra base de datos:

```bash
make down
COMPOSE_PROJECT_NAME=compania-b COMPANY=compania-b make up
```

`COMPANIES_DIR` permite tener las reglas en otra carpeta, por ejemplo en un repositorio privado de la compañía. `./seguros verificar`,
`make demo` y `make e2e` esperan los resultados de la A.

### Cambiarlas

En el portal, entra como Carlos Ruiz y abre **Reglas**. Los ficheros de `companias/` solo sirven para arrancar la primera vez: después mandan las
versiones del portal, y se pueden descargar. Desde la terminal:

```bash
./seguros reglas ver                              # versiones
./seguros reglas exportar mis-reglas               # los ficheros, para editarlos
./seguros reglas comprobar mis-reglas             # si están bien escritos, sin guardar nada
./seguros reglas importar mis-reglas --motivo "Sube la franquicia"
./seguros reglas evaluar v2                       # decisiones y primas, antes y después
./seguros reglas aprobar v2 --como marta.senior   # con --desde, a partir de una fecha
./seguros reglas volver v1 --motivo "Vuelta atrás"
./seguros reglas proponer manual.pdf              # la IA propone, con su cita; con --elegir se crea el borrador
```

- **Quién las aprueba.** Una persona distinta de quien las escribe. Property, Life y suplementos, suscripción sénior. Siniestros, siniestros
  sénior (Rosa Campos). Pagos y primas, Finanzas sénior (Pablo Rey). Cada uno necesita límite en su área.
- **Nada se edita.** Cada cambio es otra versión. Volver a la `v1` crea una nueva con su contenido.
- **Los expedientes abiertos siguen con las suyas.** El sénior de suscripción o de siniestros puede pasar uno a las nuevas desde su ficha o con
  `./seguros reglas expediente`: se recalcula y hay que volver a firmarlo. Las pólizas emitidas no cambian.
- **La evaluación no juzga si el precio es bueno.** Bloquea lo que cambia una decisión esperada. Mira también las primas y los expedientes que
  cambiarían.
- **Hay controles que ninguna compañía puede quitar:** los datos dudosos los ve una persona, un fraude en rojo va a SIU y un pago que no es
  automático lleva dos firmas.

Ver [ADR 014](docs/adr/014-reglas-por-compania.md).

### Añadir un ramo sin programar

Ningún ramo está en el código. Property, Life y Ciber son carpetas de la compañía A, como [`ramos/ciber`](companias/compania-a/ramos/ciber/). Cada una dice qué se pregunta, qué se consulta fuera, cómo
se calcula la prima, qué cubre y hasta cuánto, y qué documentos pide cada siniestro. Con eso la plataforma reconoce sus solicitudes, las lee, las
decide, emite la póliza y tramita sus siniestros y suplementos. Sus cifras son ficticias.

1. En **Reglas**, abre un borrador y pulsa **Añadir un ramo**, o copia la carpeta de Ciber y usa `./seguros reglas importar`.
2. Escribe sus casos. Cada criterio necesita uno que lo haga saltar: sin ellos no se puede aprobar.
3. Lo aprueban el sénior de suscripción y el de siniestros, y ninguno puede ser quien lo ha escrito.
4. Gobierno IA fija en **Equipo** quién puede aprobar en ese ramo y hasta cuánto. Nace con 0 para todos.

Sigue haciendo falta programar una fuente externa nueva, un proceso con otros pasos y la conexión con un PAS real. Ver
[ADR 015](docs/adr/015-ramos-configurables.md) y [ADR 016](docs/adr/016-property-y-life-son-ramos.md).

## Controles

| Comando | Qué comprueba |
| --- | --- |
| `make check` | Todo lo que pasa CI: estilo, tests, evals, especificaciones y compilación del portal |
| `make test` | Reglas, 4 ojos, idempotencia, Kill Switch, cifrado y workflows sobre un servidor de Temporal real |
| `make eval` | Los 22 casos del Golden Dataset, los 24 de lectura, los 11 de Investigación y los 43 de Clasificación. Una aprobación indebida o un dato inventado lo bloquean |
| `make gates` | Rompe 19 reglas a propósito y exige que cada control lo detecte |
| `make demo` | Todos los flujos por API, sobre la plataforma arrancada |
| `make load` | 100 Expedientes a la vez: ritmo, colas, conexiones y que no se repiten pagos ni archivos |
| `make e2e` | El recorrido de arriba en un navegador, con capturas en `data/evidence` |

`make down` para la plataforma y `make reset` borra además sus datos.

## Funcionalidad nueva

El proyecto sigue los principios de [CalculatorApp](https://github.com/ndsrf/CalculatorApp). Cada funcionalidad tiene su
especificación en [openspec/specs](openspec/specs/) y cada escenario cita la prueba que lo demuestra. Para un cambio
nuevo, pide a tu agente que use la skill `grill-with-docs`: te entrevista, anota las respuestas en el glosario y las
decisiones, y deja una propuesta en `openspec/changes/`. El proceso completo está en [AGENTS.md](AGENTS.md).

## Cambiar un workflow con Expedientes abiertos

Cada Expediente conserva la versión de workflow con la que arrancó, así que `make up` actualiza una instalación sin
perder los que esperan a una persona o a unos fondos. No se puede volver a una imagen anterior a una versión mientras
queden Expedientes de esa versión abiertos. Ver [ADR 005](docs/adr/005-versiones-de-workflow.md).

## Usar un modelo real

Por defecto, un lector simulado hace de IA. Los formatos conocidos nunca llaman al modelo. Para usar un modelo:

```bash
MOCK_LLM=false ANTHROPIC_API_KEY=... docker compose up --build
```

`OPENAI_API_KEY` activa el proveedor de respaldo. Los datos personales se sustituyen por marcadores antes de cada
llamada. Este camino tiene tests con proveedores simulados, pero no se ha probado con claves reales.

## Cómo está hecho

```
backend/aip/workflows    procesos de Temporal        backend/aip/rules      reglas deterministas
backend/aip/activities   llamadas a sistemas         backend/aip/llm        agente de extracción
backend/aip/services     gateway y mocks             backend/aip/prompts    prompts versionados
companias                reglas de cada compañía
frontend                 portal Next.js              openspec, docs         especificación y decisiones
scripts, e2e             CLI, demo y navegador       data                   PDF, SFTP y capturas
```

- [Mapa de funcionalidades](docs/feature-map.md), [glosario](docs/glossary.md) y [decisiones](docs/adr/)
- [Límites de seguridad](docs/security-boundaries.md)
- [Lo que la demo no hace](docs/non-goals.md): Kubernetes, mTLS, OpenTelemetry, y banco, PAS, firma y correo reales.
  Las cifras históricas del panel de calidad son ficticias.
- [Plan de implementación](IMPLEMENTATION_PLAN.md)

Es una demo: no la expongas a internet. Los puertos solo escuchan en `127.0.0.1` y las credenciales son de desarrollo.
