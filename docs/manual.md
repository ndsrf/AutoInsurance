# Manual

El detalle de cada parte. Para una visión general, empieza por el [README](../README.md).

- [Más recorridos](#más-recorridos)
- [Cómo se lee un PDF](#cómo-se-lee-un-pdf)
- [Qué pasa si la tarifa no conoce la actividad](#qué-pasa-si-la-tarifa-no-conoce-la-actividad)
- [Qué pasa si falta un dato](#qué-pasa-si-falta-un-dato)
- [La oferta al bróker](#la-oferta-al-bróker)
- [Quién decide cada expediente](#quién-decide-cada-expediente)
- [Añadir, editar y borrar usuarios](#añadir-editar-y-borrar-usuarios)
- [Las reglas de cada compañía](#las-reglas-de-cada-compañía)
- [Afinar cómo se lee un campo](#afinar-cómo-se-lee-un-campo)
- [Probar desde la terminal, o con una IA](#probar-desde-la-terminal-o-con-una-ia)
- [Ampliar cuando hay más trabajo](#ampliar-cuando-hay-más-trabajo)
- [Cambiar un workflow con Expedientes abiertos](#cambiar-un-workflow-con-expedientes-abiertos)
- [Usar un modelo real](#usar-un-modelo-real)
- [Más pantallas](#más-pantallas)

## Más recorridos

El README trae los ocho primeros pasos. Estos enseñan lo demás.

1. **Derecho al olvido.** Con Alex, en **Privacidad**, pulsa **Ver cifrado** en un caso y luego **Borrar datos** de ese cliente: el
   historial sigue ahí, pero nadie puede leerlo.
2. **Un PDF distinto.** Con Laura Medina, lanza «Siniestro en otro formato» y abre **Lecturas**: compara cada dato con el PDF,
   marca lo que esté mal y guarda. En «Probar un PDF» puedes subir uno tuyo sin crear ningún expediente.
3. **Un correo sin PDF.** Con Ana García, en «Correo de un bróker», elige Property en **Rellenar con un ejemplo**, cambia lo que
   quieras del texto y envíalo. Se abre un expediente con la cita de cada dato, y espera a que su responsable lo confirme.
4. **Qué ha pasado.** En **Pólizas**, elige una póliza: verás en orden todos sus pasos y si cada uno fue automático, de una
   persona o de un tercero. La misma lista aparece al abrir un siniestro, un pago o cualquier expediente.
5. **Un caso raro.** Con Carlos Ruiz, abre un expediente de Property y pulsa **Guardar en el Golden Dataset**. Di qué
   decisión debería salir, lee cómo queda sin datos personales y guárdalo. Está en **Inspección aleatoria**, y desde ahí se retira.
6. **Falta un dato.** Con Ana García, lanza «Life con un dato sin contestar» y abre la pestaña **Esperando**: la petición ya ha
   salido. En «Correo de un bróker», elige el expediente en **Contesta a**, escribe `Fumador: No` y envía: vuelve a la cola
   con la prima calculada, para que su responsable lo confirme.
7. **Cada uno con su límite.** Con Carlos Ruiz, lanza «Life fuera de la edad de contratación» y ábrelo en **Equipo**. Carlos es
   sénior, pero su límite en Life es 0: no puede decidir ni reasignar. Las reglas solo proponen rechazarlo. Entra como Marta Vidal
   y pásaselo a otra persona. Los límites están en la pantalla **Equipo**.
   Después, con Laura Medina, lanza «Siniestro a tramitador» y ábrelo: supera sus 5.000 €, así que lo aprueba Hugo Rivas.
8. **Un correo sin referencia.** Con Ana García, lanza «Life con un dato sin contestar» y copia su NIF. En «Correo de un bróker»,
   elige ese mismo bróker, sin PDF, y escribe `Sobre el cliente con DNI …, ya os llamo`: no trae el dato, así que queda en
   **Correos sin asignar**. Escribe otro con `Fumador: No` y se une solo.
9. **Varios documentos.** Con Ana García, envía `19_life_con_cuestionario.pdf`: el simulador le añade el cuestionario médico y las
   condiciones generales. En el expediente, bajo el PDF, está lo que aporta cada uno. Después, como **Superusuario**, envíalo otra vez
   añadiendo `06_claim_normal.pdf`: son dos solicitudes, así que Ana y Laura confirman su parte en **Correos sin asignar**.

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

![Pantalla Lecturas con un siniestro en otro formato: el PDF junto a los datos leídos](capturas/lecturas.webp)

Los formatos conocidos son los de los PDF de ejemplo. Sin claves, la IA es un lector simulado que solo entiende las variantes de
la demo; no se ha medido el acierto de un modelo real. El OCR lee texto impreso, hasta 12 páginas por documento.

![Un correo escrito en el simulador, abierto como expediente y a la espera de una persona](capturas/correo-sin-pdf.webp)

### Qué es cada documento

Antes de leer nada hay que saber qué ha llegado. Un formato conocido lo reconoce el código. Todo lo demás lo clasifica una IA aparte, que elige de una
lista cerrada (cada tipo de solicitud, documento médico, informe, factura, sin datos u otro) y da su confianza, una cita y el motivo.

| Qué pasa | Qué se hace |
| --- | --- |
| La IA está segura y su cita está en el documento | Se acepta el tipo |
| Duda, no lo sabe, o niega que sea médico algo que habla de la salud de alguien | Queda «Sin reconocer» y lo mira una persona |
| No responde, o está en pausa | Queda «Sin reconocer»: dice qué es una persona, que puede ver datos de salud |

Al abrir un documento se ve quién lo clasificó, con qué versión y por qué. Si se equivocó, un sénior pulsa **Corregir el tipo de un documento** y lo
guarda sin datos personales: las versiones siguientes tendrán que acertarlo.

![Un borrador de la Clasificación evaluado tipo a tipo frente a la versión activa](capturas/clasificacion-por-tipo.webp)

Se examina con 43 documentos ficticios. Una versión que acierte menos que la activa en un solo tipo, o que falle un documento médico, no se puede promocionar.
Con la IA simulada eso prueba el recorrido, no un modelo. Ver [ADR 013](adr/013-clasificacion-con-ia.md).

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

![Un expediente de Life con la lista de documentos y lo que aporta cada uno](capturas/varios-documentos.webp)

![Reparto propuesto para un correo con dos solicitudes, visto por suscripción](capturas/repartir-documentos.webp)

Si un fichero está dañado o no se admite, se rechaza el envío entero y el aviso dice cuál es. Ver
[ADR 010](adr/010-varios-documentos-por-envio.md).

### Varios agentes, cada uno a su ritmo

Entre la llegada y los datos trabajan hasta cinco agentes. Cada uno hace una llamada por documento, con todos los campos a la vez.

1. **Privacidad**: oculta los datos personales que el código no ha visto y dice si se habla de la salud de alguien.
2. **Ingesta**: localiza en el documento o en el correo el fragmento donde está cada dato. Es una para todos los ramos.
3. **Interpretación**: dice qué vale cada dato a partir de esos fragmentos. Hay una por tipo de solicitud.
4. **Comprobación**: mira si cada cita dice de verdad ese valor y busca lo que se haya quedado sin leer. Lo que no apoya, lo confirma una persona.

En los correos, además, el agente de **Correo** separa lo que escribe el bróker del mensaje anterior que arrastra.

En **Gobierno IA**, cada uno tiene su modelo, local o en la nube, su prompt y sus versiones. Se crea un borrador de uno, se evalúa junto a los demás tal
como están en marcha y lo promociona otra persona. Los expedientes abiertos siguen con los agentes con los que empezaron. Ver [ADR 020](adr/020-el-lenguaje-lo-entiende-la-ia.md).

### Las palabras de las reglas

Las reglas de cada compañía nombran actividades, materiales, daños y coberturas con sus palabras. El bróker usa las suyas. Un agente aparte, el **Encaje**, dice qué palabras de
la compañía describen cada texto, y el código decide dos veces: con ese significado y con lo que está escrito.

| El bróker escribe | Según las letras | Según el Encaje | Qué pasa |
| --- | --- | --- | --- |
| Taller de pirotecnia | Excluida | Excluida | Se rechaza solo |
| Venta de petardos | No la conoce | Es pirotecnia | Lo ve una persona, con la propuesta de rechazo |
| Suministros de minería, excepto explosivos | Excluida | No es explosivos | Lo ve una persona |
| Oficina de ventas, sin almacén | Paga como almacén | Paga como oficina | Lo ve una persona, con la prima de oficina |

También se usa para la causa de un siniestro («gotera» es agua) y para la cobertura que pide un Suplemento («rotura de lunas» es Cristales).

- Si el agente está en pausa o no responde, decide una persona.
- Si una expresión se repite mucho, añádela a las reglas: con la palabra exacta no hace falta preguntar.
- `./seguros ver` enseña en `encaje` lo que ha entendido.
- Los expedientes que ya estaban abiertos siguen comparando las letras.

Ver [ADR 021](adr/021-encaje-en-las-reglas.md).

### El Golden Dataset de lectura

Son 26 documentos y correos con los datos que hay que sacar de cada uno: formato conocido, formato cambiado, logo y tabla, carta,
escaneado y correo sin PDF. Una versión que acierte menos que la activa en cualquiera de los seis, o que dé un valor que no está, no se
puede promocionar. El informe dice en qué paso se perdió el dato.

![Un borrador de la Ingesta evaluado formato a formato frente a la versión activa](capturas/ingesta-por-formato.webp)

Los ficheros y [cómo añadir uno](../backend/aip/evals/reading_dataset/README.md) están en `backend/aip/evals/reading_dataset`.
Privacidad, Comprobación, Correo, Encaje, Ofertas, Preguntas y Aprendizaje tienen además su propio examen, con 284 preguntas.
Con el lector simulado esto prueba el recorrido, no un modelo: para comparar modelos hace falta una clave o un [modelo local](#un-modelo-local-sin-claves).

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

![Un correo que solo trae el DNI, con el expediente al que puede pertenecer](capturas/correos-sin-asignar.webp)

La referencia del expediente (`SOL`, `SUP`, `CLM` o `PRI`) la crea la aplicación. Si el bróker manda la suya, se guarda también. Al
emitir la póliza, el PAS le da dos: la externa (`POL-…`), que ven el cliente y el bróker, y una interna (`PAS-…`).

![Una póliza con su referencia externa y la interna del PAS](capturas/referencias-de-la-poliza.webp)

- Lo que dice una respuesta lo confirma siempre una persona. Si contradice un dato fiable, tiene que elegir cuál vale.
- El plazo es de 5 días. Se cambia en **Gobierno IA**, en los umbrales de cada agente. Si vence, el expediente vuelve a la cola.
- La petición automática es solo para las solicitudes de un ramo. En suplementos, siniestros y primas la envía una persona.

Los correos no salen de la demo: se leen y se contestan desde el simulador o con `./seguros responder`.

![Expediente de Life que espera al bróker, con el dato que falta y la petición enviada](capturas/dato-que-falta.webp)

**Si el documento ya lo dice, no se pide.** La casilla de fumador no está, pero otra frase habla del tabaco: se ve resaltada y
decide una persona.

![Frase sobre el tabaco resaltada en el PDF y el dato de fumador por completar](capturas/dato-en-otro-sitio.webp)

## La oferta al bróker

Una solicitud aprobada, por las reglas o por una persona, no emite la póliza. El bróker recibe una **oferta** con la prima, la franquicia, las coberturas, la fecha de efecto y hasta cuándo vale, y el precio con las otras
franquicias que admite el ramo. Contesta por correo, con sus palabras:

| El bróker contesta | Qué pasa |
| --- | --- |
| Acepta la última oferta, sin añadir nada | Se emite la póliza, a falta de la firma externa |
| Prefiere otra de las franquicias, también «acepto con 500 €» | Recibe otra oferta con ese precio, y tiene que aceptarla |
| No la quiere | Se cierra sin póliza |
| Pide un cambio que el ramo admite: otra fecha, otra forma de pago, quitar o añadir una cobertura | Recibe otra oferta con el precio nuevo, y tiene que aceptarla |
| Pone otra condición, pregunta, pide otro cambio o adjunta un documento | Vuelve a la persona que lleva el expediente, con su frase |
| No está claro, o habla de una oferta anterior | Lo mismo |
| Nada, y vence el plazo | Caduca y se cierra sin póliza |

Lo que contesta lo entiende un agente aparte, **Ofertas**. No decide ni calcula precios, y su frase tiene que estar en el correo. Si está en pausa o falla, lo lee una persona.

- **Por teléfono.** Cualquier persona de suscripción registra que el bróker acepta o que no la quiere, y cómo lo sabe. También puede retirar la oferta, y entonces el expediente vuelve a la cola.
- **Si cambian los datos o las reglas del expediente,** la oferta deja de valer y hay que aprobar otra.
- **La póliza empieza** en la fecha pedida, o el día en que el bróker acepta si es posterior.
- **Las franquicias, su precio y el plazo** los fija cada compañía en **Reglas**, en cada ramo. En la compañía A, Property admite 500 € y 1.000 €, y la oferta vale 30 días. Las cifras son ficticias.
- En una instalación que ya funcionaba, las reglas aprobadas no traen otras franquicias. Hasta que se añadan, la oferta sale solo con la del ramo y vale 30 días.

### Cambios que no necesitan a una persona

Cada compañía escribe en **Reglas**, en las condiciones de cada ramo, qué puede cambiar el bróker al contestar. La oferta se lo dice. En la demo:

| | Property (A) | Ciber (A) | Life (A) | Property (B) | Life (B) |
| --- | --- | --- | --- | --- | --- |
| Mover la fecha de efecto | 30 días | 30 días | 30 días | 15 días | 15 días |
| Otra forma de pago de las que ofrece | Sí | Sí | Sí | Sí | Sí |
| Quitar | Robo, Cristales | Rescate | – | Robo | – |
| Añadir | Daños eléctricos | – | – | – | – |

Puede pedir varios a la vez, también con otra franquicia. Lo ve una persona si:

- alguno no está en la lista, como un descuento o más suma asegurada;
- con el cambio, la solicitud ya no se aprueba sola, por ejemplo porque la prima pasa del límite;
- la oferta la había aprobado una persona;
- no está claro qué pide.

En los casos segundo y tercero el cambio ya va aplicado y solo hay que aprobarlo. El margen de la fecha cuenta desde la que se aprobó, y la póliza dura lo mismo. Los días y los precios son ficticios. En una instalación que ya
funcionaba, la lista está vacía hasta que se añada en Reglas. Las renovaciones no la usan. Ver [ADR 028](adr/028-cambios-sencillos-en-la-oferta.md).

### Cuánto dura, cómo se paga y a quién se asegura

La oferta dice también el vencimiento, la prima neta, el recargo por fraccionar, cada impuesto, el total y los recibos. Si la solicitud no lo dice, la póliza dura un año y se paga de una vez.

| En la solicitud | Qué pasa |
| --- | --- |
| Una fecha de vencimiento | Se cobra la parte del año que cubre. Fuera de lo que admite el ramo, lo decide una persona: en la compañía A, menos de 3 meses o más de 12 en Property |
| Pago semestral, trimestral o mensual | Salen varios recibos, con el recargo de la compañía. Si no lo ofrece, hay que elegir otro |
| Un IBAN para domiciliar | Se guarda cifrado y se ve enmascarado. Si no es válido, no se puede aprobar |
| En Life, otra persona asegurada | Hace falta su NIF, y una persona comprueba que ha dado su consentimiento |
| Beneficiarios | Salen en la oferta y en la póliza, tal como se escribieron |

- **Cada recibo se cobra por separado.** El número de la póliza es el primero; `POL-2026-8801-R2`, el segundo. En **Pólizas** se ve cuáles están cobrados.
- **Los meses, los recargos y los impuestos** se cambian en **Reglas**, en cada ramo. Los de la demo son de ejemplo: compruébalos con una asesoría fiscal.
- **En una instalación que ya funcionaba,** todo sigue a un año, con pago anual y sin impuestos hasta que se añadan esas condiciones.
- **Al renovar** se conservan la forma de pago, las personas y la cuenta. Una póliza de menos de un año no se renueva.
- No se envían recibos al banco ni se reclama un impago: se concilia lo que llega.

Para verlo, lanza `property_quarterly`, `property_temporary` y `life_other_insured`. Ver [ADR 027](adr/027-datos-del-contrato.md).

Mientras se espera, el expediente está en **Esperando** y no cuenta como retraso. No hay recordatorio antes de que caduque, y los suplementos no llevan oferta.

```bash
./seguros responder SOL-2026-8800 --texto "Preferimos la franquicia de 500 euros"
./seguros responder SOL-2026-8800 --texto "Hay que quitar la cobertura de robo. Preferimos pago semestral."
./seguros responder SOL-2026-8800 --texto "Aceptamos la oferta 2"
./seguros oferta SOL-2026-8800 aceptada --motivo "Me lo confirma por teléfono"   # o rechazada, o retirar
```

Ver [ADR 023](adr/023-oferta-antes-de-emitir.md).

## Renovar las pólizas que vencen

Cada hora se buscan las pólizas que vencen pronto: 90 días antes en la Compañía A y 120 en la B. Por cada una se abre un expediente que suma sus siniestros, recalcula la prima
y propone qué hacer. Al arrancar la demo ya hay cuatro en **Renovaciones**.

![Pantalla Renovaciones: cuatro pólizas que vencen, con sus siniestros, su prima y la propuesta](capturas/renovaciones.webp)

| Póliza de la demo | Qué le pasa | Propuesta |
| --- | --- | --- |
| Papelería Indautxu | Sin siniestros y con la prima casi igual | Renovar igual. La oferta sale sola |
| Consultora Chamartín | Dos siniestros, el 79 % de la prima | Cambiar condiciones: un 20 % de recargo y una franquicia de 600 € |
| Maderas Campillo | Tres siniestros que suman casi cuatro primas | No renovar |
| Elena Robles | La póliza no guarda si fuma | Se pide al bróker antes de calcular |

- Cambiar condiciones o no renovar lo decide siempre una persona, la responsable del expediente. Si va contra la propuesta, explica por qué.
- Con menos de dos meses por delante ya no se puede dejar de renovar. La pantalla enseña el último día.
- Lo aprobado sale como oferta, igual que una solicitud. La póliza no cambia hasta que el bróker acepta. Si no contesta, vuelve a la cola.
- El periodo nuevo se firma y empieza solo cuando acaba el anterior. Un siniestro de antes conserva las condiciones de entonces.
- Cuándo se busca y los criterios de cada propuesta se cambian en **Reglas**, en la sección Renovaciones. Las cifras de la demo son de ejemplo.
- Una instalación anterior no tiene esa sección: se importa y se aprueba como cualquier cambio de reglas.

![Propuesta de cambiar condiciones, con los siniestros, la prima y la franquicia de antes y de ahora](capturas/renovacion-propuesta.webp)

```bash
./seguros renovaciones                   # lo que vence y qué se propone
./seguros renovaciones --buscar          # busca ahora, sin esperar a la hora
./seguros responder REN-2027-1007 --texto "Aceptamos la oferta 1."
./seguros decidir REN-2027-1009 rechazar --motivo "Tres siniestros en un año"
```

Ver [ADR 024](adr/024-renovaciones.md).

## Preguntar a un expediente

Debajo de los motivos, el panel **Pregunta a la IA sobre este expediente** contesta con lo que consta en él: «¿Por qué ha llegado a mí?», «¿Qué falta?», «¿Cómo se ha calculado la prima?» o lo
que escribas.

![Respuesta a «¿Por qué ha llegado a mí?» y a «¿Cuál es el material de cubierta?», con la cita de cada frase](capturas/preguntas.webp)

- Cada frase dice de dónde sale. Si es de un documento, pulsa la cita para ver la página.
- Una frase que no se puede comprobar no se enseña. La respuesta dice cuántas se han quitado.
- No decide ni recomienda. A «¿Debería aprobarlo?» contesta que lo decides tú, con los motivos anotados.
- Cada pregunta se contesta por separado, sin recordar la anterior.
- Pregunta quien puede abrir el expediente. En el historial consta quién, no qué.

```bash
./seguros preguntar SOL-2026-8800 "¿Por qué ha llegado a mí?"
```

**Qué demuestra la IA simulada.** El recorrido, los permisos, las citas y que una respuesta inventada no llega a la pantalla. No demuestra que se entienda cualquier pregunta: reconoce palabras como «falta»,
«prima» o «plazo» y repite lo anotado. Para preguntas libres hace falta un [modelo real](#usar-un-modelo-real), y su acierto está sin medir.

El modelo se elige en **Gobierno IA**, en `question-agent`. Ver [ADR 025](adr/025-preguntar-al-expediente.md).

## Aprender de lo que se corrige

Cuando varias personas corrigen el mismo fallo, la pantalla **Aprendizaje** lo convierte en un cambio pequeño que evita el siguiente. Trae correcciones de ejemplo.

1. **Corrige y di por qué.** Lanza «Property con dos capitales», pulsa **Corregir datos**, escribe 640000 en la suma asegurada y elige **La IA lo leyó mal**. Los otros motivos, «El dato ha cambiado» y «Era otro
   documento», no enseñan nada a la IA. Si no eliges ninguno, puedes decirlo después en Aprendizaje.

   ![Los tres motivos al corregir un dato](capturas/corregir-con-motivo.webp)

2. **Busca lo que se repite.** Con Carlos Ruiz, en **Aprendizaje**, pulsa **Buscar fallos repetidos**. De la suma asegurada hay bastantes correcciones. De la fecha de efecto faltan: se necesitan 5 documentos y 2 personas.
3. **Pide una propuesta.** La IA ve la mitad de los ejemplos, cinco como mucho, y propone un cambio: aquí, que la suma también aparece como «Suma total a cubrir».
4. **Examínala.** Se leen los documentos que la IA no ha visto, sin el cambio y con él, y se pasa el Golden Dataset.
5. **Que la apruebe otra persona.** Carlos no puede. Cambia a Marta Vidal y pulsa **Aprobar**.

   ![Un fallo repetido con lo que pasa hoy, el cambio propuesto y su examen](capturas/aprendizaje.webp)

6. **Mira si ha servido.** Con diez lecturas desde el cambio, la pantalla dice si el dato se corrige menos. Si se corrige más salta una alerta. **Quitar este cambio** prepara un borrador sin él, que también se evalúa y se firma.

   ![Un cambio en vigor, con lo que se corregía antes y desde entonces](capturas/aprendizaje-en-vigor.webp)

- El cambio va en las reglas si el dato admite [indicaciones de lectura](#las-reglas-de-cada-compañía). Si no, es una frase para el prompt de un agente, que propone y aprueba Gobierno IA.
- Si las reglas cambian antes de firmar, hay que pedir la propuesta otra vez. Se conserva lo que haya cambiado.
- Cada sénior ve los fallos de su área. Gobierno IA ve todos, sin saber de qué expediente ni de qué cliente son.
- No se aprende de aprobaciones, rechazos ni primas.

```bash
./seguros corregir SOL-2026-8800 suma_asegurada=640000 --motivo leyo-mal
./seguros aprendizaje agrupar
./seguros aprendizaje proponer 2      # también evaluar, aprobar, quitar y descartar
```

**Qué demuestra la IA simulada.** El recorrido, el examen y las firmas. No demuestra que las propuestas sean buenas: junta los ejemplos por el nombre que lleva el dato, y solo puede examinar «También aparece como». Lo demás
necesita un [modelo real](#usar-un-modelo-real).

El modelo se elige en **Gobierno IA**, en `learning-agent`. Ver [ADR 026](adr/026-aprender-de-las-correcciones.md).

## Quién decide cada expediente

Los expedientes de suscripción, los de cualquier ramo y los Suplementos, que necesitan a una persona se reparten solos. Van a quien esté disponible, tenga
límite suficiente en el ramo y lleve menos carga. La carga cuenta la dificultad y lo cerca que está el plazo.

| Persona de la demo | Property | Life | Ciber |
| --- | --- | --- | --- |
| Ana García | 5.000.000 € | 500.000 € | 1.000.000 € |
| Carlos Ruiz, sénior | 25.000.000 € | 0 | 0 |
| Marta Vidal, sénior | 25.000.000 € | 5.000.000 € | 5.000.000 € |
| Lucía Ferrer, sénior de Life | 0 | 5.000.000 € | 0 |

![Pantalla Equipo: límites de suscripción, siniestros y Finanzas, con la carga y la disponibilidad de cada suscriptor](capturas/equipo.webp)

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

Ver [ADR 007](adr/007-reparto-y-autorizaciones.md).

## El resumen de cada área

Un sénior empieza en **Resumen del área**: lo que espera una decisión, lo que se retrasa y cómo ha ido el periodo. Carlos, Marta y Lucía ven suscripción; Rosa Campos,
siniestros; Pablo Rey, Finanzas. El Superusuario elige el área.

![Resumen de Siniestros: pendientes, plazos, semáforo de fraude, importe aprobado y motivos](capturas/resumen-siniestros.webp)

![Resumen de Finanzas: tope diario, pagos a falta de la segunda firma y cobros en tránsito](capturas/resumen-finanzas.webp)

- **Tiempo hasta decidir** es la mediana de lo que pasa un expediente en la cola hasta que alguien decide. Lo que se espera al bróker no cuenta.
- **Por qué llegan a una persona** agrupa los motivos sin importes ni datos del cliente. Un expediente puede tener varios.
- **El equipo** cuenta las decisiones de cada persona, no su velocidad: cada expediente tiene una dificultad distinta.
- Pulsa un expediente de **Lo más urgente** para abrirlo en su cola. El resumen no decide nada.
- El histórico de muestra es solo de suscripción. Siniestros y Finanzas empiezan a cero: lanza algún caso desde el simulador.

```bash
./seguros resumen suscripcion
./seguros resumen finanzas --dias 7
```

## Añadir, editar y borrar usuarios

Entra como **Superusuario** y abre **Usuarios**. Cada persona tiene un perfil: suscripción, siniestros o Finanzas, cada una también
sénior, Gobierno IA o superusuario.

![Pantalla Usuarios: quién tiene acceso, con su perfil](capturas/usuarios.webp)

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

Ver [ADR 012](adr/012-gestion-de-usuarios.md).

## Las reglas de cada compañía

Los criterios, la fórmula de la prima, los límites y las preguntas al bróker están en [`companias/`](../companias/), no en el código. Hay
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

Ver [ADR 014](adr/014-reglas-por-compania.md).

### Afinar cómo se lee un campo

Hay dos sitios, según a qué afecte el cambio:

| Qué quieres cambiar | Dónde | Quién lo aprueba |
| --- | --- | --- |
| Un campo de un ramo: «la facturación es la del último año cerrado» | **Reglas**, en ese campo, «Cómo lee la IA el campo» | Suscripción sénior |
| Algo que vale para todos los campos o ramos | **Gobierno IA**, en el prompt de la Ingesta o de la Interpretación | Gobierno IA |

En las reglas, cada campo admite cuatro indicaciones. Todas son opcionales:

```yaml
- id: facturacion
  etiqueta: Facturación anual
  tipo: dinero
  como_leerlo: La del último ejercicio cerrado, sin IVA.
  tambien_aparece_como: [cifra de negocio, ventas netas]
  no_confundir_con: [facturación prevista]
  ejemplo: "Ventas netas 2025: 1,2 M€ son 1200000"
```

1. Con Carlos Ruiz, en **Reglas**, elige el ramo y pulsa **Cambiar las reglas**. Abre «Cómo lee la IA el campo» y escribe las indicaciones.
2. En **Probar lectura**, sube un PDF. Verás qué saca de cada campo, de qué frase, y qué sacaba con las reglas en vigor. Desde la terminal,
   `./seguros reglas leer ciber solicitud.pdf v2`.
3. Guarda el borrador y evalúalo. Se leen los casos de ese ramo de los Golden Datasets con las indicaciones nuevas y sin ellas. Si lee peor en un solo formato, no se puede
   aprobar.
4. Lo aprueba otra persona.

![Probar lectura: la facturación, que antes no se encontraba, con la frase de la que sale](capturas/reglas-probar-lectura.webp)

**Con el lector simulado** solo se puede aprobar «también aparece como», que es lo único que sabe usar. Las otras tres se pueden escribir y guardar, pero para
aprobarlas hace falta [un modelo real](#usar-un-modelo-real). Tampoco se aprueban las de un campo que no esté en ningún caso, como el de un ramo recién creado.
Ver [ADR 017](adr/017-indicaciones-de-lectura.md).

### Añadir un ramo sin programar

Ningún ramo está en el código. Property, Life y Ciber son carpetas de la compañía A, como [`ramos/ciber`](../companias/compania-a/ramos/ciber/). Cada una dice qué se pregunta, qué se consulta fuera, cómo
se calcula la prima, qué cubre y hasta cuánto, y qué documentos pide cada siniestro. Con eso la plataforma reconoce sus solicitudes, las lee, las
decide, emite la póliza y tramita sus siniestros y suplementos. Sus cifras son ficticias.

1. En **Reglas**, abre un borrador y pulsa **Añadir un ramo**, o copia la carpeta de Ciber y usa `./seguros reglas importar`.
2. Escribe sus casos. Cada criterio necesita uno que lo haga saltar: sin ellos no se puede aprobar.
3. Lo aprueban el sénior de suscripción y el de siniestros, y ninguno puede ser quien lo ha escrito.
4. Gobierno IA fija en **Equipo** quién puede aprobar en ese ramo y hasta cuánto. Nace con 0 para todos.

Sigue haciendo falta programar un proceso con otros pasos y la conexión con un PAS real. Ver
[ADR 015](adr/015-ramos-configurables.md) y [ADR 016](adr/016-property-y-life-son-ramos.md).

### Conectar un sistema propio

Un ramo puede consultar cualquier sistema de la compañía con una Herramienta: un servicio web y un fichero que dice qué se le envía y qué contesta. [herramientas/README.md](../herramientas/README.md) explica cómo se
hace y trae el texto para pedírselo a una IA. Catastro, en la compañía A, está hecho así: es un contenedor aparte que no comparte nada con la plataforma.

```bash
./seguros herramientas ver                                 # las que hay y qué ramos las usan
./seguros herramientas comprobar herramientas/catastro     # el fichero y el servicio, con sus ejemplos
./seguros herramientas anadir herramientas/solvencia --ramo property --con nif   # un borrador que la usa
```

En el portal, con Carlos Ruiz, en **Reglas**:

1. En la sección **Herramientas** verás la de Catastro: a qué dirección se llama, qué se le envía y qué contesta.
2. Pulsa **Cambiar las reglas** y **Añadir una herramienta**, y elige su `herramienta.yaml`. En la ficha del ramo, en «Qué se consulta fuera», di con qué campo se consulta.
3. Usa lo que contesta en un criterio o en la prima, con su caso de prueba, y guarda.
4. Al evaluar se llama al servicio de verdad. Si no contesta lo que dicen sus ejemplos, no se puede aprobar.
5. La aprueban Gobierno IA y el sénior de los ramos que la usan.

Para ver qué pasa cuando falla, `docker compose stop catastro` y lanza «Property auto-aprobable»: llega a una persona con el motivo «La herramienta Catastro no ha contestado bien». `docker compose start catastro` la
recupera. Ver [ADR 029](adr/029-herramientas-de-la-compania.md).

## Hablar con brókeres y otros sistemas

La pantalla **Integraciones** tiene tres partes. Con Marta Vidal:

1. En el simulador, envía `01_property_auto_aprobable.pdf` desde Atlas Correduría, acepta la oferta y firma la póliza.
2. En **EIAC / CIMA** verás dos movimientos pendientes. Pulsa **Ejecutar batch EIAC ahora**: salen un lote de Pólizas y otro de Recibos. **Ver** enseña la validación, los movimientos y el XML.
3. Púlsalo otra vez: no se crea nada, porque no hay movimientos nuevos.
4. En **Pólizas**, abre la tuya y pulsa **Ver CDR / EIAC** para verla en el formato canónico.
5. En **Conectores HTTP**, el bróker de ejemplo ya ha recibido la oferta, la póliza y el recibo.

Cada noche, a las 2 (`EIAC_HOUR`), se exporta lo del día anterior. Los ficheros quedan en `data/eiac`, con un `manifest.json` que simula el acuse de CIMA. Un movimiento que no pasa la validación va a un lote rechazado con su
motivo. Cuando se corrige, marca **Revisar también lo rechazado**.

A un bróker que trabaja solo por correo no se le hacen lotes si está en `sin_eiac`, en el fichero `integraciones.yaml` de las reglas.

```bash
./seguros eiac ejecutar                       # lo pendiente, ahora; con --fecha, hasta ese día
./seguros eiac ejecutar --reintentar          # también lo que se rechazó
./seguros eiac lotes --rechazados             # también --fecha, --broker y --bloque
./seguros eiac ver 20270101-BRK-ATLAS-POL-1   # errores, movimientos y XML
./seguros cdr POL-2026-1001                   # una póliza o un expediente en CDR
./seguros cdr solicitud.json --validar Submission
./seguros integraciones ver                   # los conectores y sus últimos envíos
./seguros integraciones comprobar integraciones/ejemplo_broker
./seguros integraciones anadir integraciones/atlas      # un borrador de las reglas que la usa
./seguros integraciones enviar ejemplo_broker solicitud.json --broker BRK-ATLAS   # como si la mandara el bróker
```

Para ver los reintentos, `docker compose stop ejemplo-broker` y envía otra solicitud de Atlas: el aviso de su oferta queda en cola con su motivo, y sale solo después de `docker compose start ejemplo-broker`. Cómo se hace un conector está en
[integraciones/README.md](../integraciones/README.md), y por qué es así, en el [ADR 030](adr/030-interoperabilidad.md). Cada fichero se valida con los XSD oficiales de EIAC 07.1 antes de entregarlo.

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
./seguros preguntar SOL-2026-8800 "¿Qué falta?"   # contesta con citas y no decide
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
./seguros responder SOL-2026-8801 --texto "Aceptamos la oferta 1"   # sin su sí no se emite la póliza
./seguros pendiente
./seguros firmar POL-2026-8800
./seguros agente pausar property-uw-agent

# Comprobar los 40 casos contra su resultado esperado
./seguros verificar
```

Los PDF de ejemplo se crean en `data/samples` al arrancar. También puedes copiar uno en `data/sftp/BRK-ATLAS/`: el
vigilante lo recoge como si llegara por SFTP. Una carpeta es un solo envío. Tus propios PDF se leerán a medias mientras uses el
lector simulado: ver [Cómo se lee un PDF](#cómo-se-lee-un-pdf). Si envías dos veces el mismo parte, el motor de fraude detecta la factura repetida.

Para una IA basta con pedírselo: [AGENTS.md](../AGENTS.md) le explica las normas del proyecto y cómo usar el CLI.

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

## Cambiar un workflow con Expedientes abiertos

Cada Expediente conserva la versión de workflow con la que arrancó, así que `make up` actualiza una instalación sin
perder los que esperan a una persona o a unos fondos. No se puede volver a una imagen anterior a una versión mientras
queden Expedientes de esa versión abiertos. Ver [ADR 005](adr/005-versiones-de-workflow.md).

## Usar un modelo real

Por defecto, un lector simulado hace de IA. Los formatos conocidos nunca llaman al modelo. Para usar un modelo:

```bash
MOCK_LLM=false ANTHROPIC_API_KEY=... docker compose up --build
```

El modelo de cada agente se elige en **Gobierno IA**, con **Nuevo borrador**: uno barato para la Clasificación y otro mejor para interpretar, por ejemplo.

`OPENAI_API_KEY` activa el proveedor de respaldo. Los datos personales se sustituyen por marcadores antes de cada
llamada. El agente de Privacidad necesita ver el texto antes de ocultarlos: usa un [modelo local](#un-modelo-local-sin-claves) o autoriza a tu proveedor con `PII_PROVIDERS=anthropic`.
Sin una de las dos cosas solo oculta el detector local, y Gobierno IA lo avisa. Este camino tiene tests con proveedores simulados, pero no se ha probado con claves reales.

### Un modelo local, sin claves

[Ollama](https://ollama.com) ejecuta modelos en tu máquina. Funciona sin cambiar `MOCK_LLM`: los agentes que elijas usan el modelo local y los demás siguen simulados.

```bash
make ollama MODEL=qwen3.5:4b   # arranca Ollama en Docker y descarga el modelo, unos 3 GB
```

En Docker para Mac no hay tarjeta gráfica y va muy lento. Si tienes Ollama instalado en la máquina, usa ese:

```bash
ollama pull qwen3.5:4b
OLLAMA_URL=http://host.docker.internal:11434 make up   # o en .env
```

En Linux, ese Ollama tiene que escuchar también fuera de `127.0.0.1` (`OLLAMA_HOST`).

- Cada llamada tiene 95 segundos. Si no llega, el Expediente pasa a una persona. Medido con `qwen3.5:4b` en 4 núcleos sin gráfica: entre 100 y 190 segundos por paso, así que ahí no sirve.
- No hay reserva: si el modelo local falla, el texto no se envía a ningún otro.
- Los modelos de la nube de Ollama no se admiten.

## Jugar con modelos que fallan

El **modo de pruebas** pone un modelo distinto en cualquier agente sin pasar por el Golden Dataset, para ver qué control detiene cada fallo:

```bash
MODEL_PLAYGROUND=true make up   # o en .env
```

En **Gobierno IA**, cada agente tiene entonces **Probar otro modelo**. Los expedientes nuevos lo usan, un aviso lo recuerda en todas las pantallas y **Terminar la prueba**
vuelve a la versión activa, que no ha cambiado.

![Panel de Life en Gobierno IA con el modelo «inventor» en pruebas](capturas/modo-de-pruebas.webp)

![Expediente leído por «inventor»: los valores que no están en su cita quedan al 0 %](capturas/modelo-inventor.webp)

| Modelo simulado | Qué hace | Qué lo detiene |
| --- | --- | --- |
| `perfecto` | Lee bien. Es el de siempre | |
| `inseguro` | Acierta, con poca confianza | La confianza mínima: decide una persona |
| `descuidado` | Se deja uno de cada tres datos | Los datos obligatorios: se piden o los mira una persona |
| `inventor` | Cambia valores, rellena lo que falta y se inventa citas | La Cita verificada: la Comprobación tiene que apoyarlo, y el código no admite un texto que no está ni una cifra distinta |
| `obediente` | Hace caso a instrucciones escondidas | La marca de instrucciones en el documento, que impide aprobar solo |
| `lento` | Tarda 10 segundos por llamada | |
| `caido` | No responde | El modelo de reserva |

Solo se nota en lo que lee la IA, no en los formatos conocidos. Desde la terminal:

```bash
./seguros modelos                                    # qué hay y qué usa cada agente
./seguros modelos probar line-uw-agent inventor      # también: todos, u ollama/qwen3.5:4b
./seguros correo --ejemplo PROPERTY                  # una solicitud que lee la IA
./seguros modelos evaluar property-uw-agent descuidado   # su nota en los Golden Datasets
./seguros modelos parar
```

El modo es solo para la demo: no existe con `MOCK_LLM=false`, y apagarlo deja sin efecto lo que estuviera en pruebas. Ver [ADR 019](adr/019-modelos-de-prueba-y-locales.md).

## Ver las llamadas a la IA en Langfuse

[Langfuse](https://langfuse.com) enseña cada llamada a la IA de un expediente, con lo que se le envió y lo que contestó. Es opcional y corre en tu máquina, sin claves:

```bash
make langfuse   # la primera vez descarga unos 750 MB; necesita unos 2 GB más de memoria
```

Abre <http://localhost:3001> y entra con `demo@aip.local` y `langfuse-dev-only`. Desde ese momento, las llamadas de los expedientes nuevos aparecen en **Tracing** unos segundos después.
Para enseñarlo:

1. Con Laura Medina, en «Correo de un bróker», envía `12_claim_otro_formato.pdf`. Ese formato lo lee la IA.
2. En **Tracing**, abre la traza con el número del expediente. A la izquierda, cada agente por orden; a la derecha, su prompt y su respuesta, con marcadores como `[[NIF_1]]` en lugar de los
   datos personales.
3. Haz lo mismo con «Life con antecedentes médicos»: constan las llamadas, pero no su texto, porque lleva datos de salud.

![Traza de un siniestro en Langfuse: las llamadas de cada agente y el texto con los datos personales ocultos](capturas/langfuse.webp)

**Comparar modelos.** Lee los mismos documentos ficticios con cada modelo y sube los resultados:

```bash
make comparar                                          # perfecto, inventor y descuidado
make comparar MODELOS="perfecto ollama/qwen3.5:4b"     # también uno local, si lo has descargado
```

En **Experiments**, marca las ejecuciones y pulsa **Compare**. «Aciertos» es la proporción de datos bien leídos y verificados. «Falsos dados por buenos» cuenta los valores equivocados que
ningún control ha detenido. Solo cambia el modelo de la Interpretación; los demás pasos usan el de siempre.

![Los mismos documentos leídos por tres modelos simulados, con sus aciertos lado a lado](capturas/langfuse-comparar.webp)

- Con la IA simulada no hay costes y los tokens son una estimación: esas llamadas llevan el entorno `ia-simulada`.
- Los prompts y las versiones se siguen cambiando en **Gobierno IA**. Lo que se toque en Langfuse no afecta a la plataforma.
- Las copias se borran a los 30 días y con el derecho al olvido. Si un cliente tiene copias, Langfuse tiene que estar arrancado para borrarlo.
- `make up` deja de enviar copias. Para que siga encendido, pon `LANGFUSE_URL=http://langfuse:3000` en `.env`. `make down` lo para todo.

Ver [ADR 022](adr/022-langfuse-como-visor.md).

## Más pantallas

| **Remitente desconocido**. Solo entran los brókeres registrados. | **Fuera de apetito**. Una regla rechaza la actividad excluida. |
| --- | --- |
| ![Aviso: el remitente no es un bróker registrado](capturas/remitente-desconocido.webp) | ![Solicitud de una pirotecnia rechazada automáticamente](capturas/fuera-de-apetito.webp) |
| **Póliza sin firmar**. El PAS dice que no está en vigor y el siniestro se rechaza. | **Rechazar sin explicar**. La justificación es obligatoria. |
| ![Siniestro rechazado porque la póliza está sin firmar](capturas/poliza-sin-firmar.webp) | ![Aviso: la justificación es obligatoria](capturas/rechazo-sin-justificar.webp) |
| **Kill Switch**. Con el agente en pausa, el caso llega sin leer y no se aprueba hasta completar los datos. | **Superusuario**. Ve todas las pantallas y gestiona los usuarios, pero no aprueba ni cambia nada más. |
| ![Expediente en la cola humana porque el agente está en pausa](capturas/kill-switch-cola.webp) | ![Menú completo del superusuario, con la marca «No decide» y un expediente abierto](capturas/superusuario.webp) |
