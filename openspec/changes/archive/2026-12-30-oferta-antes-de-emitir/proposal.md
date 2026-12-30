# Cotizar antes de emitir la póliza

## Why

Una solicitud dentro de apetito acababa en una póliza sin que el bróker hubiera visto el precio. En la práctica primero se cotiza: el bróker recibe un precio, puede pedir otra franquicia u otro cambio, y la póliza se emite si acepta.

Javier pidió la cotización antes de emitir porque cree que es el flujo real.

## What Changes

- Toda solicitud nueva aprobada, por las reglas o por una persona, sale como una **Oferta** con su prima, franquicia, coberturas, fecha de efecto y caducidad. La póliza se emite solo si el bróker acepta la última.
- Cada compañía dice en las reglas de su ramo qué otras franquicias admite, por cuánto multiplican la prima y cuántos días vale una Oferta. Si el bróker elige una de ellas, sale una Oferta nueva sin que intervenga nadie.
- Un agente nuevo, **Ofertas**, dice qué contesta el bróker: acepta, rechaza, pide un cambio u otra cosa. Tiene su prompt con versión, modelo, Kill Switch y Golden Dataset. El código decide qué se hace con ello.
- Una condición, una pregunta, otro cambio o una duda las atiende una persona, que puede contestar, corregir y enviar otra Oferta.
- Una persona puede registrar lo que el bróker dice por teléfono, o retirar una Oferta.
- Si no contesta en plazo, la Oferta caduca y el Expediente se cierra sin póliza.
- El mecanismo (`OfferWorkflow`) no supone que sea una solicitud nueva, para que lo usen las renovaciones.

## Límites

- Los Suplementos siguen como antes: no llevan Oferta.
- No se avisa al bróker antes de que caduque la Oferta. Una respuesta posterior no reabre el Expediente: hace falta una solicitud nueva.
- No hay un interruptor para volver a emitir sin Oferta.
- Aceptar no sustituye a la firma externa de la póliza, que sigue después.
- La evaluación usa la IA simulada. Prueba el recorrido y los controles, no el acierto de un modelo real.

## Supuestos sin confirmar

1. La Oferta vale 30 días en Property y Life y 15 en Ciber en la compañía A, y 20 en la B.
2. Las franquicias que se pueden elegir y cuánto cambian la prima son cifras ficticias.
3. Un sí claro y sin condiciones a la última Oferta emite la póliza sin una persona, también si la solicitud la aprobó una persona.
4. La póliza empieza en la fecha pedida, o el día en que se acepta si es posterior.
5. Como mucho salen cinco Ofertas seguidas sin una persona.
6. La Oferta respeta las reglas con las que salió, aunque después se aprueben otras.

## Impact

Workflow de suscripción, reglas de cada ramo, Gobierno IA, portal, CLI, evaluaciones y documentación. Versión 15 de workflow: los Expedientes abiertos terminan sin Oferta, como empezaron. Sin migración. El agente se crea con `make up`.

En una instalación que ya funcionaba, las reglas aprobadas no traen otras franquicias: hay que añadirlas en Reglas. Mientras tanto la Oferta sale solo con la franquicia del ramo y vale 30 días.
