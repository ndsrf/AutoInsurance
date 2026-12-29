# La cita tiene que apoyar un sí o un no

## Why

Con el modelo simulado `inventor`, un documento que dice «No fuma» quedó como «Fumador: Sí», verificado al 99 %: el código comprobaba que la cita existe, pero no que
conteste lo mismo. Javier pidió corregirlo.

## What Changes

En los campos de sí o no, la cita tiene que contestar lo mismo que el modelo. Si no lo hace, o no está claro, el dato queda sin verificar, con confianza 0.

## Decisiones de diseño

- Se mira la frase entera de la página, no solo la cita: recortar «fuma» de «No fuma» no sirve.
- Hace falta un sí o un no escrito. «Fuma diez cigarrillos al día» queda sin verificar aunque el modelo acierte: el código no interpreta el significado.
- El valor propuesto se conserva, para que quien confirma la lectura lo vea junto a la cita.

## Impact

`backend/aip/llm/client.py` y `backend/aip/documents/reader.py`. Sin migración, versión de workflow ni cambios de prompt.
