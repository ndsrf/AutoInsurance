# ADR 026: Aprender de las correcciones con borradores, no con entrenamiento

## Estado

Aceptada. Sigue el [ADR 001](001-el-modelo-propone.md) y se apoya en el [ADR 017](017-indicaciones-de-lectura.md) y el [ADR 020](020-el-lenguaje-lo-entiende-la-ia.md).

## Contexto

Una corrección arregla un Expediente, pero la IA repite el fallo en el siguiente. Aprender sin control tiene dos riesgos: que se copie el despiste de una persona y que un documento malicioso acabe cambiando
las instrucciones de la IA.

## Decisión

- **Se aprende cambiando textos con versión, no el modelo.** Lo aprendido es una Indicación de lectura en las reglas o una frase en el prompt. Se lee, se compara y se quita.
- **La persona dice por qué corrige.** Solo cuenta lo que la IA leyó mal, y el código comprueba que el valor bueno estaba en el documento y que lo leyó la IA.
- **Un agente nuevo, Aprendizaje, con dos tareas separadas:** juntar y proponer. No aplica nada ni sabe de qué Expediente o de qué persona es cada ejemplo.
- **Hacen falta 5 documentos distintos y 2 personas.** Un nombre propuesto tiene que estar en al menos 2 de los documentos.
- **Lo que enseña no examina.** Las correcciones se reparten por la huella del documento. El agente ve como mucho 5, y con las demás se compara la lectura sin el cambio y con él.
- **El examen va dentro de la evaluación que ya existía.** Un borrador que sale de Aprendizaje no se puede firmar sin superarlo, además del Golden Dataset, y lo firma otra persona.
- **Se guardan las frases, no los documentos.** Van anonimizadas y cifradas, y se vacían con el Crypto-shredding. El examen vuelve a leer el original, y su informe solo dice si se acertó.
- **El estado se calcula,** no se guarda: un cambio está en vigor si está en lo que rige, aunque haya versiones posteriores. Quitarlo parte de lo que rige hoy.
- **Si no mejora, se avisa.** No se quita solo: volver atrás también necesita evaluación y firma.

## Alternativas descartadas

- **Reentrenar un modelo:** no se puede leer qué ha cambiado, cuesta más y ata a un proveedor.
- **Meter las correcciones como ejemplos en cada llamada:** llevaría datos de un cliente a la lectura de otro.
- **Aplicarlo solo si aprueba el examen:** quitaría los 4 ojos justo donde un tercero puede influir en lo que se aprende.
- **Aprender de aprobaciones y rechazos:** el criterio está en las reglas, y las cambia una persona.

## Consecuencias

- Un fallo raro no se aprende nunca. Para eso siguen estando las Indicaciones escritas a mano.
- Con pocas correcciones el examen es pequeño: tres aciertos de tres no garantizan nada. Por eso se vigila después.
- La comparación de antes y después no separa el efecto del cambio de otras causas, como que llegue otro tipo de documento.
- Gobierno IA ve frases anonimizadas de todas las áreas. Un nombre que Privacidad y el código no reconozcan podría quedar en ellas.
- La IA simulada solo prueba el recorrido. Si las propuestas son buenas se sabrá con un modelo real.
