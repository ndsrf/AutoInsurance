# El lenguaje lo entiende la IA, no los patrones

## Why

Muchas partes del producto interpretaban lo que escribe una persona con listas de palabras y expresiones regulares: si un documento es médico, si «fuma diez cigarrillos al día» es un sí, dónde empieza el
correo anterior o qué es un nombre. Solo acertaban si estaba escrito como se esperaba. «900 mil euros» se leía como 900 y se daba por verificado, «tiene diabetes» no contaba como dato de salud y un nombre en
minúsculas salía hacia el proveedor.

Javier pidió usar IA para entender respuestas, campos, datos personales y tipos de documento, con Golden Dataset, evaluación y prompts versionados. La única excepción son los datos con estructura. También pidió que
cada compañía pueda elegir un modelo local o en la nube para cada acción por separado, y evaluar por ahora con la IA simulada.

## What Changes

- Tres agentes nuevos: **Comprobación**, **Privacidad** y **Correo**, cada uno con su prompt, su versión, su modelo, su Kill Switch y su Golden Dataset.
- La Interpretación devuelve los valores ya entendidos, y la Comprobación dice si la cita los apoya y busca lo que se ha quedado sin leer.
- Desaparece la reserva por palabras de la Clasificación. Si la IA no responde, una persona dice qué es el documento.
- Los datos de salud los reconoce Privacidad, no una lista de palabras.
- Gobierno IA enseña los agentes nuevos y avisa de quién recibe el texto sin ocultar.

## Qué sigue en el código

Lo que tiene estructura: los Formatos conocidos, la forma y el dígito de control de NIF e IBAN, teléfonos, correos electrónicos, nuestras referencias y la sintaxis de los ficheros de reglas. También que cada cita exista,
que lo que se lee tal cual esté en ella y que las cifras no la contradigan. Las frases más conocidas para manipular a una IA siguen avisando siempre, además de las que encuentre la Comprobación.

## Límites

- La evaluación usa la IA simulada. Prueba el recorrido y los controles, no el acierto de un modelo: los patrones de antes viven ahora en ella (`backend/aip/llm/mock_language.py`).
- Las reglas de la Compañía siguen comparando textos: una actividad excluida o una cobertura solo se reconocen por sus palabras. Cambian decisiones y primas, y van en otro cambio.
- Son hasta cuatro llamadas por documento en vez de dos, y más presupuesto de tokens.

## Supuestos sin confirmar

1. `PII_PROVIDERS` empieza vacía: ningún proveedor externo ve el texto sin ocultar hasta que la Compañía lo autorice.
2. Se duplica el presupuesto de tokens de los agentes que leen y de la Clasificación, que pasa de 30 a 60 segundos.
3. Sin la IA, un documento sin Formato conocido espera a una persona, también si su título parece claro.

## Impact

Lectura, entrada de correos, Gobierno IA, portal, CLI, evaluaciones y documentación. Sin migración ni versión de workflow. Los agentes nuevos se crean con `make up`. Una instalación que ya existe conserva sus prompts y
umbrales hasta que se promocione un borrador.
