# ADR 019: Modelos simulados con defectos, modelos locales y un modo de pruebas

## Estado

Aceptada. Amplía el [ADR 001](001-el-modelo-propone.md) y el [ADR 004](004-dependencias-de-la-demo.md).

## Contexto

Cada agente ya tenía su proveedor y su modelo, pero sin claves daba igual cuál se eligiera: contestaba siempre el mismo lector simulado, que además acierta. No se
podía ver qué pasa cuando un modelo falla ni probar una IA de verdad sin pagarla. Y un modelo que falla no supera el Golden Dataset, así que tampoco se podía activar.

## Decisión

- El proveedor **Simulado** tiene siete modelos (`backend/aip/llm/mock_models.py`). Todos parten de la respuesta del lector simulado y la estropean siempre igual.
  Se eligen por agente, así que la Ingesta y la Interpretación pueden fallar de formas distintas.
- El proveedor **Ollama** llama a un modelo local. Funciona también con `MOCK_LLM=true`: un agente puede tener una IA de verdad y los demás, una simulada.
- Un modelo local no tiene reserva. Quien lo elige no espera que, si falla, el texto salga a un proveedor ni que conteste uno simulado: el Expediente pasa a una
  persona. Los modelos de la nube de Ollama se rechazan.
- El **modo de pruebas** pone un modelo simulado o local en lugar de la versión activa sin pasar por el Golden Dataset. Es otro estado, `trial`, y no una promoción:
  la activa sigue siendo la misma, con ella se comparan los borradores y los Casos guardados, y vuelve al terminar la prueba.
- El modo se enciende al arrancar con `MODEL_PLAYGROUND=true` y no desde el portal. Con `MOCK_LLM=false` no existe. Al apagarlo, lo que estuviera en pruebas deja de usarse.
- Una prueba cambia el modelo y el prompt. Los umbrales y las Consultas permitidas son los de la versión activa.
- Mientras hay algo en pruebas, el portal lo avisa en todas las pantallas y a todos los roles. Empezar y terminar queda en la auditoría.
- Un modelo simulado no se promociona ni pasa a Shadow. Uno local sí, por el camino de siempre: evaluación y 4 ojos.

## Alternativas descartadas

- **Permitir promocionar sin superar el Golden Dataset en la demo:** bastaría un ajuste mal puesto para que una versión sin probar quedara como activa.
- **Encenderlo desde el portal:** quien puede promocionar versiones podría saltarse la evaluación.
- **La API de Ollama compatible con OpenAI:** no deja ampliar el contexto en cada llamada, y por defecto un documento largo se recorta sin avisar.

## Consecuencias

- Los defectos solo se notan en lo que lee la IA. Un Formato conocido lo lee el código, con cualquier modelo.
- Una prueba no exige 4 ojos. Lo que lee la IA espera de todas formas a que una persona lo confirme.
- Un modelo local tiene 95 segundos por llamada, para que quepan los dos pasos en el plazo de la lectura. En CPU, uno de 4B no siempre llega.
- Ollama identifica un modelo por su nombre, y ese nombre puede apuntar a otro fichero después de volver a descargarlo. La traza guarda solo el nombre.
