# Golden Dataset de lectura, IA en dos pasos y solicitudes sin PDF

## Why

El Golden Dataset pregunta si se decide bien, con PDF generados en el formato conocido. Ningún caso dice si se lee bien un
documento con logo y tabla, una carta o un correo, y se puede promocionar un modelo que lea peor. Además, un bróker que
escribe los datos en el propio correo recibe un error, y el simulador no deja escribir ese correo.

## What Changes

- **Golden Dataset de lectura**: 19 documentos y correos, con los datos que hay que sacar de cada uno. Seis formatos:
  conocido, cambiado, logo y tabla, carta, escaneado y correo sin PDF.
- **Dos pasos de IA**: la Ingesta localiza el fragmento donde está cada dato y la Interpretación dice qué vale. Cada una
  tiene su proveedor, modelo, prompt, versión, evaluación y promoción.
- **Puerta de lectura**: una versión que lea peor que la activa en algún formato, o que dé un valor que no está, no se
  promociona. El informe dice en qué paso se perdió cada dato.
- **Solicitudes sin PDF**: el texto de un correo abre un Expediente, que siempre confirma una persona.
- **Simulador y CLI**: asunto y texto del correo, con un ejemplo por tipo.
- Sin migración y sin Versión de workflow nueva.

Son deltas sobre funcionalidades que ya existen. No hay sección nueva en el mapa.

## Decisiones de diseño

Están en el [ADR 008](../../../../docs/adr/008-lectura-en-dos-pasos.md).

## Fuera de alcance

- Guardar una Lectura real como caso del Golden Dataset de lectura.
- Leer a la vez el PDF y el texto del correo que lo trae en una solicitud nueva.
- Medir el acierto de un modelo real: hace falta una clave.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier pidió los tres formatos, el correo sin PDF, el cuerpo del correo en
el simulador y una IA distinta por paso el 2026-12-29. No ha confirmado expresamente:

1. Que «ingesta» sea localizar los datos en el documento, común a todos los ramos, e «interpretación» darles valor, una por
   ramo.
2. Que leer peor en un solo formato bloquee, aunque la media mejore.
3. Que, al promocionar un paso, las evaluaciones pendientes del otro haya que repetirlas.
4. Que un correo de más de 20.000 caracteres, o que nombre un Expediente que no está abierto, se rechace.

## Impact

Lectura (`backend/aip/llm/`), activities, gateway, CLI, portal, pruebas y documentación. En `backend/aip/evals/` se añade el
dataset nuevo, autorizado por la petición, y `runner.py` aprende a llevar la Ingesta; sus casos y mínimos no cambian.
