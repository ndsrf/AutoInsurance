# ADR 015: Un ramo nuevo es una definición, no un programa

## Estado

Aceptada. El [ADR 016](016-property-y-life-son-ramos.md) cambia una parte: Property y Life también son Ramos.

## Contexto

Property y Life tienen su workflow, su agente, sus permisos y sus pantallas escritos en el código. El [ADR 014](014-reglas-por-compania.md) sacó de él los
criterios y la prima, pero añadir otro ramo, como Ciber, seguía obligando a programar en todos esos sitios.

## Decisión

- Un **Ramo configurable** es una carpeta `ramos/<id>/` del Paquete de reglas. Se versiona, se evalúa y se aprueba con él: no hay otro editor ni otro motor.
- Tiene dos partes, como las demás secciones: suscripción, que aprueba el sénior de suscripción, y siniestros, que aprueba el de siniestros.
- Un solo workflow, `LineUnderwritingWorkflow`, y un solo agente, `line-uw-agent`, sirven para todos, en el namespace `uw-ramos`. Siniestros, Suplementos,
  pagos y primas usan los workflows que ya había.
- Los tipos de Expediente dejan de ser una lista cerrada: `CIBER` es válido si las reglas en vigor tienen el ramo `ciber`. Los nombres del producto están reservados.
- El formulario estándar se deduce de la definición. El código lo lee sin IA, y otra maquetación se lee con IA, como en los demás ramos.
- Las **Consultas** salen de una lista cerrada, `LINE_LOOKUPS`. El ramo dice cuáles y con qué dato; se hacen siempre, porque aquí no elige un modelo.
- Los sublímites van en la póliza emitida. Un siniestro de un ramo ya retirado usa las reglas con las que se emitió su póliza.
- Los casos son obligatorios: cada parte tiene los suyos y cada criterio salta en alguno. Sin ellos no se aprueba.
- Un ramo nuevo nace sin límites para nadie. Mientras no los haya, sus Expedientes quedan sin asignar.
- La versión 11 de los workflows marca desde cuándo existe. Los Expedientes anteriores no cambian: ninguno pasa por lo nuevo.

## Alternativas descartadas

- **Escribir Ciber como Property y Life:** el siguiente ramo costaría lo mismo.
- **Pasar también Property y Life a esta forma:** obligaría a volver a probar lo que ya funciona, sin ganar nada hoy.
- **Un workflow que se dibuje en el portal:** permitiría saltarse los 4 ojos, el Kill Switch o la petición al bróker. Los pasos son del producto; el ramo pone los datos.
- **Un agente por ramo:** habría que dar de alta y evaluar uno en cada caso. El prompt no nombra ningún ramo, y los campos le llegan con el Expediente.

## Consecuencias

- Una fuente externa nueva, o un proceso con otros pasos, sigue siendo código.
- El Kill Switch de `line-uw-agent` detiene todos los Ramos configurables a la vez.
- Cada Compañía evalúa sus ramos con sus propios casos. El Golden Dataset del producto solo trae documentos de Ciber.
- Property tiene dos Consultas parecidas a las de los ramos, pero no comparten definición: Property no se ha tocado.
