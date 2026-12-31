# Aprender de las correcciones

## Why

Cuando alguien corrige un dato mal leído, el Expediente queda bien pero la IA vuelve a fallar en el siguiente. Las correcciones se perdían.

## What Changes

- Cada corrección se guarda con su motivo, que se dice con un clic. Solo enseña lo que la IA leyó mal.
- Agente nuevo, Aprendizaje (`learning-agent`): junta las que fallan igual y propone una Indicación de lectura o, si el dato no las admite, una frase para el prompt.
- El cambio es un borrador. Se examina con correcciones que el agente no vio y con el Golden Dataset, y lo aprueba otra persona.
- Desde que rige se compara cuánto se corrige el dato. Si empeora se abre una alerta, y el cambio se puede quitar.
- Pantalla «Aprendizaje» (`/learning`), `./seguros aprendizaje`, `./seguros corregir --motivo` y trece Expedientes de ejemplo.

Pedido por Javier el 2026-12-30, que aprobó este ciclo y sus límites. La sección nueva del mapa, `correction-learning`, se aprueba con el PR.

## Decisiones de diseño

Están en el [ADR 026](../../../../docs/adr/026-aprender-de-las-correcciones.md).

## Límites

- La IA simulada junta los ejemplos por el nombre que lleva el dato. Demuestra el recorrido y los controles, no si un modelo real propone bien.
- Con ella solo se puede examinar «También aparece como». Lo demás necesita un modelo real.
- No aprende de aprobaciones, rechazos ni primas.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado:

1. Los umbrales del examen: 80 % de aciertos, dos documentos reservados como mínimo y ninguno estropeado.
2. Diez lecturas desde el cambio para decir si ha servido, comparadas con los 30 días anteriores.
3. Que buscar fallos repetidos lo pida una persona, sin hacerlo solo cada cierto tiempo.
4. Que una frase para el prompt la proponga y la apruebe Gobierno IA, no el área.
5. Que decir el motivo sea opcional al corregir.
6. Que Gobierno IA vea las frases anonimizadas de todas las áreas, sin Expediente ni valores.

## Impact

Gateway, alertas, portal, CLI, evaluación, tests y documentación. Migración 0016, sin Versión de workflow. Un servicio nuevo de un solo uso, `learning-samples`, deja los ejemplos.
