# Lectura de documentos: comprobar qué se entiende de cada PDF

## Why

Los PDF de los brókeres llegan con maquetaciones distintas y pueden cambiar sin aviso. Hoy todos pasan por el Agente de
extracción, también los estándar. Un escaneado se rechaza, porque solo se lee la capa de texto, y no hay forma de saber
si se está leyendo bien a un bróker concreto.

## What Changes

- **Formatos conocidos sin IA.** El código lee los PDF estándar si encajan enteros. Cualquier duda los saca de ahí.
- **Lo demás, con IA y una persona.** Un formato cambiado, distinto o escaneado va siempre a la Cola humana, con el motivo.
- **OCR local** con Tesseract para páginas sin texto fiable.
- **Pantalla `/readings`** y comandos `leer`, `lecturas` y `revisar-lectura`: comparar con el PDF, señalar lo mal leído, ver
  el acierto por bróker y formato, y probar un PDF sin abrir un Expediente.
- Versión de workflow 4. Los Expedientes abiertos de versiones anteriores terminan como empezaron.
- Tres escenarios y tres PDF de ejemplo nuevos.

Funcionalidad nueva, `document-reading`, aprobada por Javier el 2026-12-28 con su pantalla.

## Decisiones de diseño

- **Encaja o no encaja.** El lector de formatos no da confianzas intermedias ni datos parciales: un dato probable leído sin
  IA y sin nadie delante es el peor error posible.
- **OCR antes que enviar la imagen al modelo.** Así la cita se comprueba contra un texto y los datos personales se
  ocultan antes de llamar al proveedor. El OCR se equivoca en acentos y cifras, y por eso confirma una persona.
- **La revisión no aprueba.** Mide y corrige la Lectura. La decisión sigue teniendo su pantalla, su rol y sus firmas.

## Fuera de alcance

- Aprender formatos solo, letra manuscrita y una cola para los envíos cuyo tipo no se reconoce.
- Medir el acierto de un modelo real: hace falta una clave y PDF reales de brókeres.
- El Golden Dataset, que sigue evaluando al Agente de extracción con los casos que tenía.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado expresamente:

1. Que todo lo leído con IA espere a una persona, por mucha confianza que tenga.
2. Que la IA siga sin actuar con el Kill Switch activado, y que entonces tampoco se lean los formatos conocidos.
3. Que cualquiera con acceso al Expediente pueda revisar su lectura.

## Impact

Lectura, workflows (una rama en `extract`), gateway, migración Alembic `0004`, imagen del backend (Tesseract), CLI, portal, tests
y documentación. Sin cambios en prompts, evals ni umbrales.
