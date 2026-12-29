# Clasificar los documentos con IA

## Why

El tipo de cada documento se decidía por palabras. Falla cuando un bróker usa otro título, otro idioma o un documento que menciona varias
cosas: un «Health questionnaire» quedaba sin reconocer.

## What Changes

1. Un agente nuevo, la **Clasificación** (`classification-agent`), elige el tipo de una lista cerrada y da su confianza, una cita y el motivo.
2. Un Formato conocido y una página sin texto los sigue clasificando el código, sin IA.
3. Si la IA duda, el documento queda sin reconocer y lo mira una persona. Si no responde, las palabras de antes sirven de reserva, y también lo
   mira una persona.
4. Tiene su modelo, prompt, evaluación, promoción y Kill Switch en Gobierno IA.
5. Su Golden Dataset compara tipo a tipo con la versión activa. Una versión que empeora en uno, o que falla un documento médico, no se promociona.
6. Cada documento guarda con qué versión se clasificó, con qué confianza y por qué.
7. Suscripción sénior puede guardar el tipo correcto como caso de evaluación, sin datos personales.

## Decisiones de diseño

En el [ADR 013](../../../../docs/adr/013-clasificacion-con-ia.md).

## Fuera de alcance

- Que la IA reparta los documentos entre solicitudes: lo sigue haciendo el código.
- Separar dos solicitudes que vienen en el mismo PDF.
- Cambiar el tipo de un documento en un Expediente abierto: la corrección solo sirve para evaluar.
- Guardar correcciones de siniestros, primas o Suplementos: solo Property y Life, como los demás casos guardados.

## Supuestos sin confirmar

Javier aceptó la propuesta: lista cerrada, una persona si hay duda, evaluación por tipo, versión fijada, y el código para los formatos conocidos y
como reserva. No ha confirmado:

1. Confianza mínima de 0,90, 30 segundos por documento y las 4 primeras páginas como máximo.
2. Que «sin datos» necesite también que el título lo confirme: es el único tipo que nadie lee ni mira.
3. Que el texto de un correo sin PDF también lo clasifique la IA.
4. Que la IA no pueda contradecir un título de documento médico: queda sin reconocer.

## Impact

Gateway, Gobierno IA, QA, portal, CLI, tests y documentación. Sin migración ni versión de workflow. El gateway llama ahora al modelo al recibir
un envío.
