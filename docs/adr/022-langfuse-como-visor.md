# ADR 022: Langfuse, como visor opcional de las llamadas a la IA

## Estado

Aceptada. Amplía el [ADR 003](003-crypto-shredding-y-worm.md) y el [ADR 019](019-modelos-de-prueba-y-locales.md).

## Contexto

Jaeger enseña por dónde pasa una petición, pero no está pensado para mirar prompts y respuestas. Las trazas cifradas de cada Expediente sí los tienen, y se leen de una en una.
Para ver una llamada con su contexto, o dos modelos con los mismos documentos, hace falta otra herramienta.

## Decisión

- **Langfuse es una copia para mirar, no una fuente.** Los prompts, sus versiones, la evaluación y los 4 ojos siguen en la plataforma. Nada lee de Langfuse para decidir.
- **Apagado por defecto.** `make langfuse` lo arranca en la misma máquina y enciende la copia. Sin `LANGFUSE_URL` no se envía nada.
- **Un Expediente es una traza,** con un identificador que sale de su número. Así se puede borrar sin buscarla.
- **Solo texto ya redactado.** El de una llamada que puede llevar datos de salud no se copia: van el modelo, los tokens y el tiempo. El de Privacidad tampoco, porque lo ve antes de ocultar nada.
- **El Crypto-shredding lo alcanza.** Langfuse guarda el texto sin la clave del Expediente, así que destruirla no basta: se le pide que borre. Si hay copias y no contesta, el borrado entero se
  rechaza antes de destruir ninguna clave, y se puede repetir. El archivador lo repasa a los 5 minutos, por si quedaba una copia de camino.
- **Las copias caducan a los 30 días** (`LANGFUSE_RETENTION_DAYS`). Lo hace el archivador: en Langfuse, los plazos son de pago.
- **Si Langfuse se cae, se pierden copias, no Expedientes.** Se envían desde otro hilo y sin esperar.
- **Comparte PostgreSQL y MinIO,** con un usuario propio en cada uno que no ve los datos de la plataforma. Añade ClickHouse y Valkey.
- **`make comparar`** sube una copia del Golden Dataset de lectura, que es ficticio, y una ejecución por modelo. Solo cambia el de la Interpretación. No aprueba nada.

## Alternativas descartadas

- **Gestionar allí los prompts y el Golden Dataset:** habría dos sitios que mandan, y el de fuera no exige evaluación ni 4 ojos.
- **Enviar las mismas trazas que a Jaeger:** no llevan texto a propósito, y añadirlo lo dejaría también en Jaeger.
- **Langfuse Cloud:** el texto saldría de la máquina.

## Consecuencias

- Langfuse necesita unos 2 GB más de memoria y su primera descarga pesa unos 750 MB.
- El texto está en claro en ClickHouse, y también, uno o dos días, en el bucket `langfuse`: Langfuse guarda ahí cada envío en bruto y no lo quita al borrar una traza. MinIO lo elimina al cumplir un día.
- Tras un borrado, las copias dejan de verse en segundos, pero ClickHouse solo las marca. Siguen en su disco hasta que reescribe ese trozo, sin plazo. Con datos reales habría que forzarlo
  (`APPLY DELETED MASK`) o cifrar ese volumen.
- La redacción no acierta siempre: lo que se le escape queda también en la copia.
- Quien entra en Langfuse ve todas las copias. No usa los roles de la plataforma y leerlas no queda en la auditoría.
- Con la IA simulada no hay costes, y los tokens son una estimación. El entorno `ia-simulada` separa esas llamadas de las de un modelo real.
