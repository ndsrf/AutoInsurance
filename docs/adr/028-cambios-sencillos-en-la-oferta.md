# ADR 028: El bróker consigue sin una persona los cambios que las reglas admiten

## Estado

Aceptada. Amplía la Oferta del [ADR 023](023-oferta-antes-de-emitir.md) y las condiciones del [ADR 014](014-reglas-por-compania.md).

## Contexto

El bróker acepta muchas veces «si empieza el día 1» o «con pago semestral». Solo la Franquicia tenía respuesta automática: lo demás esperaba a una persona, que casi siempre decía que sí.

## Decisión

- **La lista es de la Compañía,** en `cambios_del_broker` de cada Ramo: margen de la fecha de efecto, forma de pago y coberturas que se quitan o se añaden, con su precio. Lo que no está escrito lo decide una persona.
- **El agente de Ofertas dice qué pide,** con un valor y su frase. No sabe si se admite. El código comprueba que la frase dice ese día o esa cobertura.
- **Todo o nada.** Si una sola cosa no está en la lista, una persona ve la respuesta entera.
- **Se vuelve a decidir con el cambio hecho.** Las reglas de siempre calculan la prima y dicen si se aprueba sola. Si no, lo ve una persona.
- **Lo que aprobó una persona lo cambia una persona.** Ya le llega aplicado y solo tiene que aprobar.
- **Siempre sale otra Oferta.** El bróker acepta un precio que ha visto, como con la Franquicia. Si el agente entiende mal un mes, se ve ahí.
- **El margen cuenta desde la fecha aprobada,** no desde la última Oferta: cinco cambios seguidos no lo alargan.
- **La fecha y el pago pasan a ser datos del Expediente,** con su cita. Las coberturas se guardan aparte: la solicitud no las pregunta.
- **La póliza recuerda qué coberturas cambió el bróker,** para que la Renovación les ponga el mismo precio.

## Alternativas descartadas

- **Que el agente diga si la condición es fácil:** decidiría el modelo, y un correo podría convencerle.
- **Usar `recargo_por_cobertura` para añadir:** es el precio de un Suplemento, igual para todas. Quitar necesita uno por cobertura.
- **Emitir directamente si el precio no cambia:** ahorra un correo, pero una fecha mal entendida emitiría una póliza que nadie ha pedido.

## Consecuencias

- Versión 18 de workflow y prompt 2 del agente de Ofertas, sin migración. Unas reglas anteriores no tienen lista y conservan su huella.
- Con el prompt anterior, un cambio sigue llegando a una persona.
- Las Renovaciones no admiten estos cambios todavía.
- Los precios y los márgenes de la demo son ficticios.
