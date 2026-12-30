# ADR 020: El lenguaje lo entiende la IA; el código comprueba lo que tiene estructura

## Estado

Aceptada. Amplía el [ADR 001](001-el-modelo-propone.md) y el [ADR 008](008-lectura-en-dos-pasos.md), y sustituye la reserva por palabras del [ADR 013](013-clasificacion-con-ia.md).

## Contexto

El producto interpretaba con listas de palabras y expresiones regulares lo que escribe una persona: respuestas de sí o no, datos que faltan, tipos de documento, nombres, datos de salud, la referencia del bróker o el
correo que se arrastra al contestar. Ampliar las listas no se acaba nunca, y sus fallos no se ven: «900 mil euros» pasaba por 900 euros verificados.

## Decisión

- **Todo lo que hay que entender lo dice un agente.** Cada acción es un agente propio, con su prompt, versión, modelo, Kill Switch y Golden Dataset. Una Compañía puede poner cada uno en local o en la nube sin tocar los demás.
- **El código se queda con lo que tiene estructura:** Formatos conocidos, NIF e IBAN con su dígito de control, teléfonos, correos, nuestras referencias y los ficheros de reglas.
- **Tres agentes de apoyo.** La **Comprobación** mira si cada cita dice lo que se afirma, busca lo que se ha quedado sin leer y avisa de órdenes escondidas. **Privacidad** oculta los datos personales que no tienen forma propia y dice si se
  habla de salud. El **Correo** separa lo escrito de lo arrastrado y encuentra la referencia del bróker.
- **Un agente de apoyo solo puede hacer el resultado más prudente.** La Comprobación quita confianza, Privacidad oculta más, y lo que propone el Correo tiene que estar escrito.
- **Los controles del código no se quitan.** La cita tiene que existir. Un texto, un NIF o un IBAN tienen que estar en ella. Una cifra solo puede diferir de la escrita por miles o por millones, que es lo que hacen las palabras. Una fecha tiene
  que llevar su día y su año.
- **Privacidad ve el texto antes que nadie,** así que solo trabaja con un modelo local o con un proveedor autorizado en `PII_PROVIDERS` y en `HEALTH_PROVIDERS`. La primera empieza vacía. Sin autorización oculta el detector local, y
  todo se trata como dato de salud. Su traza no guarda ni el texto ni la respuesta.
- **Sin IA nadie adivina.** Si la Clasificación no responde, el documento espera a una persona y se trata como si pudiera ser médico.
- **Los patrones de antes son ahora la IA simulada** (`backend/aip/llm/mock_language.py`). El producto no los usa.

## Alternativas descartadas

- **Pedir a la Interpretación que se corrija a sí misma:** quien se equivoca al leer tiende a dar por buena su lectura. Con otro agente se puede poner otro modelo.
- **Una llamada por campo:** enviaría el documento entero muchas veces. Con una por paso, el coste no crece con el número de campos.
- **Quitar también los controles del código:** dos modelos que se equivocan igual darían por bueno un importe inventado.
- **Conservar la reserva por palabras:** clasificaba sin que se notara que nadie había entendido el documento.
- **Usar por defecto un modelo local en Privacidad:** la demo arranca sin Ollama. Dejar `PII_PROVIDERS` vacía protege lo mismo.

## Consecuencias

- Hasta cuatro llamadas por documento en vez de dos, más la de Privacidad y a veces la Comprobación al clasificarlo. El presupuesto de tokens de quien lee se ha duplicado, y el plazo de una lectura pasa de 200 a 400 segundos.
- Con un proveedor real y sin autorizar a nadie en Privacidad, los datos de salud no se distinguen y solo se usan los proveedores de `HEALTH_PROVIDERS`, también como respaldo.
- Si Privacidad está en pausa no se lee nada con IA. Los Formatos conocidos siguen.
- Los Expedientes abiertos antes de este cambio no tienen Comprobación: en sus lecturas nuevas, un sí o no, una opción o una cifra escrita con palabras los confirma una persona.
- Una instalación que ya existe conserva sus prompts y umbrales anteriores hasta que se promocione un borrador.
- La evaluación con la IA simulada prueba el recorrido y los controles. No dice cuánto acierta un modelo.
- Las reglas de las Compañías todavía comparan textos por sus palabras (`contiene`, `valores`, coberturas). Es otro cambio, porque mueve decisiones y primas.
