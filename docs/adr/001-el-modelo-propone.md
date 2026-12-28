# ADR 001: El modelo propone, el código decide

## Estado

Aceptada.

## Contexto

Las solicitudes, partes y justificantes llegan en PDF escritos por terceros. Un modelo de lenguaje puede leerlos, pero también puede inventar cifras o seguir instrucciones metidas en el documento. Las decisiones mueven pólizas y dinero.

## Decisión

El Agente de extracción solo propone valores con página y cita. El código comprueba la cita, convierte los tipos y pone confianza 0 a lo que no puede verificar. El Motor de reglas (`backend/aip/rules/`) calcula la prima y la cobertura y decide la ruta con los umbrales de la versión del agente fijada al iniciar el Expediente. El Kill Switch, en cambio, se consulta en el momento.

## Consecuencias

- Las reglas se prueban sin modelo y el mismo dato da la misma decisión.
- Un dato dudoso acaba en la Cola humana, con más trabajo manual a cambio.
- La verificación demuestra que el texto está en el documento, no que el documento diga la verdad ni que el modelo haya elegido la frase correcta en campos de texto.
