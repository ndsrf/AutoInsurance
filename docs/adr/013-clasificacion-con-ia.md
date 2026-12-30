# ADR 013: La IA propone qué es cada documento

## Estado

Aceptada. Sustituye la parte del [ADR 010](010-varios-documentos-por-envio.md) que dejaba el tipo de cada documento solo al código.
El [ADR 020](020-el-lenguaje-lo-entiende-la-ia.md) quita la reserva por palabras y la comprobación del título: sin IA lo dice una persona, y los datos de salud los reconoce Privacidad.

## Contexto

El tipo de cada documento salía de una lista de palabras. Un «Health questionnaire» o un informe con otro título quedaban sin reconocer, y una
carta que hablaba de varias cosas podía abrir el trámite equivocado. Ampliar la lista no se acaba nunca.

## Decisión

- La **Clasificación** (`classification-agent`) es otro agente, con su versión, su modelo, su prompt y su Kill Switch. Elige un tipo de una lista
  cerrada, con su confianza, una cita y el motivo, o contesta que no lo sabe.
- El código sigue clasificando, sin IA, los Formatos conocidos y lo que no tiene texto que leer.
- Lo que contesta el modelo es una propuesta ([ADR 001](001-el-modelo-propone.md)). `backend/aip/rules/sorting.py` la acepta si la cita está en el
  documento y la confianza llega al mínimo. Si no, el documento queda sin reconocer y lo mira una persona.
- Una factura y un documento Sin datos son los únicos tipos que pueden seguir sin que nadie los mire, así que piden más: ninguno se acepta si el documento
  intenta dar instrucciones, y «sin datos» necesita que también lo diga su título.
- Si el título es de un documento médico, la IA no puede decir que es otra cosa: queda la duda.
- Si la IA no responde, está en pausa o se le acaba el presupuesto, deciden las palabras de antes, que son la **reserva**. Con ella nada sigue sin una persona.
- Se envían las 4 primeras páginas, hasta 3.000 letras de cada una, con los datos personales ocultos.
- Se clasifica al recibir el Envío, antes de abrir nada: de ello depende qué se abre y quién puede verlo. Repetir un Envío con su Clave de idempotencia
  no vuelve a llamar al modelo.
- El reparto entre solicitudes lo sigue haciendo el código. El modelo dice qué es un documento, no de quién es.
- Una versión nueva se examina tipo a tipo. No se promociona si acierta menos que la activa en alguno, aunque la media mejore, ni si falla un solo documento
  médico.
- Suscripción sénior puede guardar el tipo correcto de un documento como Caso guardado. El Expediente no cambia.

## Alternativas descartadas

- **Que la IA clasifique también los Formatos conocidos:** ya se reconocen enteros con código; sería más coste y otra forma de fallar.
- **Un paso más de la Ingesta:** se clasifica antes de saber el ramo, y cambiar una cosa obligaría a volver a evaluar la otra.
- **Clasificar dentro del workflow:** todavía no hay Expediente, y un Envío puede acabar en dos o en ninguno.
- **Rechazar el Envío si la IA no responde:** la reserva reconoce bastante, y una persona cubre el resto.

## Consecuencias

- Cada documento sin Formato conocido cuesta una llamada más, y la respuesta al bróker puede tardar unos 30 segundos más, o el doble si el Envío lleva más de 8
  documentos así.
- El gateway llama al modelo cada vez que entra un documento así, no solo para evaluar borradores.
- Las llamadas de un Envío que no llega a abrir ningún Expediente quedan contadas, pero sin traza: no hay clave de cliente con la que cifrarla.
- Con el modelo simulado, el Golden Dataset de Clasificación prueba el recorrido y no el acierto de un modelo.
