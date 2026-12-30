# ADR 021: La IA dice con qué palabra de las reglas encaja un texto

## Estado

Aceptada. Completa el [ADR 020](020-el-lenguaje-lo-entiende-la-ia.md), que dejó fuera las reglas de la Compañía, y sigue el [ADR 001](001-el-modelo-propone.md).

## Contexto

Las reglas nombran actividades, materiales, daños y coberturas con sus palabras, y el Motor de reglas las buscaba letra a letra. Fallaba en los dos sentidos: «Venta de petardos» no era pirotecnia y podía
aprobarse, y «Suministros de minería, excepto explosivos» se rechazaba por nombrar lo que niega. También cambiaba el precio: «Oficina de ventas, sin almacén» pagaba como almacén.

## Decisión

- **Un agente nuevo, Encaje,** recibe los textos que miran las reglas y la lista cerrada de palabras de la Compañía. Contesta qué palabras describen cada texto. No conoce la regla, el importe ni la consecuencia.
- **El código decide dos veces,** con lo que entiende el agente y con las palabras tal como están escritas. Si las dos dan lo mismo, el Expediente sigue solo. Si cambia la decisión, la prima o lo que hay que pedir, decide una
  persona, que ve el motivo y la propuesta. La prima que se le enseña es la del significado.
- **Sin respuesta no se adivina.** Si el agente está en pausa, falla o contesta algo que no está en la lista, decide una persona.
- **Un texto igual a una palabra de la lista no se pregunta.** «Oficina» es oficina.
- **Solo vale para lo que escribe una persona en texto libre.** Los importes, los sí o no y los campos con opciones cerradas ya llegan entendidos de la lectura.
- **Es comportamiento nuevo del workflow,** con la versión 14. Los Expedientes que ya estaban abiertos siguen con las palabras.

## Alternativas descartadas

- **Hacer caso solo al agente:** una sola respuesta equivocada aprobaría una actividad excluida o cambiaría un precio sin que nadie lo viera.
- **Pedir a cada Compañía listas de sinónimos:** es el mismo problema con más trabajo.
- **Que lo diga la Interpretación al leer:** no se ejecuta con los Formatos conocidos, y ataría la lectura a unas reglas que cambian por su cuenta.

## Consecuencias

- Una llamada más en casi todos los Expedientes, con todos sus textos a la vez. También en los de Formato conocido, que se siguen leyendo sin IA pero ya no se deciden siempre sin ella.
- Más trabajo para las personas: lo que antes pasaba solo por no reconocerse, o se rechazaba por una palabra suelta, ahora se revisa. Una Compañía lo reduce añadiendo a sus reglas las palabras que se repiten.
- Si las dos lecturas se equivocan igual, nadie lo ve. Para eso están el Golden Dataset y el QA Sampling.
- Una dirección no se envía, y los datos personales que aparezcan en un texto se ocultan antes.
- Los casos de prueba escritos en las reglas comprueban las reglas, no al agente: comparan las palabras.
- La pregunta de siniestros previos y los antecedentes médicos siguen comparándose tal cual con lo que dice cada fuente. Cualquier diferencia ya lleva a una persona.
- La evaluación con la IA simulada prueba el recorrido y los controles. No dice cuánto acierta un modelo.
