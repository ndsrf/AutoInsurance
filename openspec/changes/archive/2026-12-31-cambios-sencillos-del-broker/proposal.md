# Aceptar solos los cambios sencillos del bróker

## Why

Cuando el bróker acepta una Oferta con una condición, el Expediente va siempre a una persona, aunque sea empezar unos días después. Solo la Franquicia tenía respuesta automática.

Javier aprobó una lista de cambios admitidos por compañía y ramo, porque ahorra trabajo cuando el cambio es pequeño.

## What Changes

- Cada Ramo dice en sus condiciones qué puede cambiar el bróker sin una persona: la fecha de efecto, con un margen en días; la forma de pago, entre las que ofrece; y qué coberturas puede quitar o añadir, con su efecto en la prima.
- Si todo lo que pide está en la lista y el resultado se sigue aprobando solo, sale otra Oferta con el precio nuevo. El bróker tiene que aceptarla.
- Va a una persona si pide algo que no está en la lista, si el resultado ya no cumple las reglas de aprobación automática o si no está claro.
- La Oferta dice al bróker qué puede cambiar.
- El agente de Ofertas devuelve cada cambio con su valor y su frase. El código lo compara con la lista y calcula el precio.

## Límites

- Un descuento, la suma asegurada o una exclusión siguen siendo de una persona.
- Las Renovaciones no admiten estos cambios: solo otra Franquicia, como hasta ahora. Sí conservan el precio de las coberturas que el bróker cambió al contratar.
- La evaluación usa la IA simulada. No dice cuánto acierta un modelo real.

## Supuestos sin confirmar

1. El margen de la fecha es de 30 días en la compañía A y 15 en la B, antes o después de la fecha aprobada y nunca antes de hoy.
2. Las coberturas que se pueden cambiar y sus precios son ficticios.
3. Si la Oferta la aprobó una persona, el cambio también lo ve una persona. Ya va aplicado: solo tiene que aprobarlo.
4. Si cambia la fecha de efecto, la póliza dura lo mismo.
5. Siguen saliendo cinco Ofertas seguidas como mucho.

## Impact

Suscripción, reglas de cada Ramo, agente de Ofertas (prompt 2), Golden Dataset de Ofertas (13 casos más, autorizados por Javier), portal, CLI y documentación. Versión 18 de workflow: los Expedientes abiertos terminan como empezaron. Sin migración.

En una instalación que ya funcionaba, las reglas aprobadas no traen la lista y todo sigue yendo a una persona hasta que se añada en Reglas. El prompt nuevo llega al promocionar un borrador del agente.
