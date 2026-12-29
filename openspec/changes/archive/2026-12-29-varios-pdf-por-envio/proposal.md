# Varios PDF en un mismo envío

## Why

Un envío solo admitía un PDF. Un bróker que manda la solicitud, el cuestionario médico y la factura en un correo tenía que enviarlos de
uno en uno, y cada uno abría un Expediente distinto.

## What Changes

1. El correo, la API de documentos y SFTP admiten hasta 10 documentos por envío, con 100 páginas y 40 MB en total. En SFTP, una carpeta es
   un envío.
2. El código clasifica cada documento: solicitud, cuestionario médico, informe, factura, sin datos (condiciones generales, logotipos) u otro.
3. Se buscan los datos en todos y se juntan con las reglas de las Respuestas del bróker: se rellena lo que falta y lo que contradice un dato
   fiable lo elige una persona. Cada dato dice de qué documento sale.
4. Si hay dos solicitudes distintas, no se abre nada: el envío queda en «Correos sin asignar» con un reparto propuesto, y una persona lo
   confirma o lo cambia. Cada área confirma lo suyo.
5. Lo que no sirve también se guarda y se puede ver, marcado como «Sin datos». No se envía a la IA.

## Decisiones de diseño

En el [ADR 010](../../../../docs/adr/010-varios-documentos-por-envio.md).

## Fuera de alcance

- Leer Word, Excel u otros ficheros. PNG y JPEG se convierten a PDF y pasan por OCR.
- Separar dos solicitudes que vienen dentro del mismo PDF.
- Leer el texto del correo cuando una solicitud nueva trae PDF: sigue sin tenerse en cuenta.
- La API JSON, que no lleva documentos.

## Supuestos sin confirmar

Javier aceptó los cinco puntos. No se ha hecho la entrevista de `grill-with-docs`, y no ha confirmado:

1. Los límites: 10 documentos, 100 páginas y 40 MB.
2. Que un cuestionario médico, un informe o un documento no reconocido impidan la decisión automática, aunque no aporten ningún dato.
3. Que un siniestro cuya factura coincide en número e importe con el parte se pueda pagar sin que nadie la mire.
4. Que un fichero dañado o de un tipo no admitido rechace el envío entero, con su nombre en el aviso.
5. Que dos solicitudes del mismo tipo sean la misma solo si coinciden en el cliente o la póliza y no se contradicen en lo que las identifica.

## Impact

Gateway, vigilante SFTP, workflows, portal, CLI, tests y documentación. Migración `0011` y versión 8 de workflow.
