# ADR 025: Preguntar a un Expediente, con citas y sin decidir

## Estado

Aceptada. Sigue el [ADR 001](001-el-modelo-propone.md) y el [ADR 020](020-el-lenguaje-lo-entiende-la-ia.md).

## Contexto

Quien recibe un Expediente quiere saber por qué está ahí y qué falta. La respuesta existe, repartida entre los motivos, los datos, el Historial y los documentos. Una IA puede juntarla,
pero una respuesta falsa bien escrita es peor que ninguna: quien la lee está a punto de firmar.

## Decisión

- **El código escribe lo que consta.** `backend/aip/dossier.py` convierte los motivos, los datos, los importes y el Historial en frases numeradas. Con las páginas de los documentos, son las únicas fuentes.
- **Un agente nuevo, Preguntas,** contesta con frases y la cita de cada una. No tiene Consultas ni credenciales, y no recibe nada de otros Expedientes.
- **Una frase sin respaldo no se enseña.** El código exige que cada cita esté, literal, en su fuente y que las cifras de la frase estén en lo citado. Después, la Comprobación dice si la cita apoya la frase. Se
  cuenta cuántas se han retirado.
- **No decide ni recomienda.** Si se le pide, contesta con un texto fijo y los motivos anotados. La operación solo lee, así que tampoco podría cambiar nada.
- **No es un paso del workflow.** Contesta la API, y por eso no hay Versión de workflow nueva y una pregunta no retrasa ningún Expediente.
- **Pregunta quien puede abrir el Expediente.** En la auditoría quedan la persona, la versión y las fuentes, sin la pregunta ni la respuesta. Lo enviado al modelo va en la traza, cifrado con la clave del Expediente.
- **El presupuesto es aparte,** por Expediente y día. Preguntar mucho no deja sin leer un documento que llegue después.

## Alternativas descartadas

- **Dar al modelo los datos en bruto:** tendría que saber qué significa cada campo, y una cita de un JSON no le dice nada a una persona.
- **Una búsqueda por similitud:** un Expediente cabe entero en una llamada.
- **Una conversación con memoria:** una respuesta mala de antes contaminaría las siguientes y habría que guardarla. Se puede añadir si hace falta.
- **Que proponga la decisión:** quien firma acabaría siguiendo a la IA, y el QA Sampling mediría sus aciertos, no los de la persona.

## Consecuencias

- Hasta tres llamadas por pregunta: Privacidad, Preguntas y Comprobación. Con un modelo local puede tardar minutos.
- La cita demuestra que el texto existe, no que la respuesta sea completa. El modelo puede dejarse algo, y eso solo lo mide el Golden Dataset.
- Si lo anotado está mal, la respuesta también lo estará, y con cita. Por eso se dice de dónde sale cada frase.
- La IA simulada reconoce palabras de la pregunta y repite lo anotado. La evaluación prueba el recorrido y los controles. No dice si un modelo entiende una pregunta cualquiera.
