# ADR 023: La póliza se emite solo si el bróker acepta la Oferta

## Estado

Aceptada. Sigue el [ADR 001](001-el-modelo-propone.md) y el [ADR 020](020-el-lenguaje-lo-entiende-la-ia.md).

## Contexto

Una solicitud dentro de apetito acababa en una póliza emitida sin que el bróker hubiera visto el precio. En la práctica primero se cotiza y después se emite, y muchas veces el bróker pide otra franquicia por el camino.

La respuesta llega por correo, en lenguaje libre: «adelante», «nos encaja, pero con 500 de franquicia», «lo consulto y os digo». Entender mal una de ellas emite un seguro que nadie ha pedido.

## Decisión

- **Toda solicitud nueva aprobada sale como Oferta,** la aprueben las reglas o una persona. No hay un interruptor para saltarse el paso.
- **Se emite lo que dice la última Oferta.** El mensaje, lo que se ve en el portal y lo que recibe el PAS salen del mismo dato, que se guarda en el Expediente y no se vuelve a calcular.
- **Un agente nuevo, Ofertas,** dice si el bróker acepta, rechaza, pide un cambio u otra cosa, y cita su frase. No conoce la decisión ni calcula precios. Tiene su prompt, modelo, Kill Switch y Golden Dataset.
- **El código decide qué se hace.** Solo un sí sin nada más a la última Oferta emite sin una persona. Una condición, una pregunta, un documento adjunto, dos mensajes seguidos, una Oferta anterior o una cita que no está en el correo van a la Cola humana.
- **Otra franquicia de la lista es otra Oferta.** También si dice «acepto con 500»: el bróker acepta siempre un precio que ya ha visto. Como mucho salen cinco seguidas.
- **Las franquicias y su precio son datos del Ramo,** en `condiciones.yaml`, igual que los días que vale una Oferta. El bróker recibe el precio de cada una en el primer mensaje.
- **Una persona manda más que el correo.** Puede registrar lo que le dicen por teléfono o retirar la Oferta, con un motivo. Si en ese momento se está leyendo un correo, vale lo que ella registra.
- **Si cambian los datos o las reglas del Expediente, la Oferta deja de valer** y hay que aprobar otra.
- **El mecanismo es una clase aparte,** `OfferWorkflow`, que no supone que el Expediente sea una solicitud nueva. Quien la usa le da una propuesta y recibe el desenlace.
- **Es comportamiento nuevo del workflow,** con la versión 15. Los Expedientes que ya estaban abiertos terminan sin Oferta.

## Alternativas descartadas

- **Un enlace para aceptar con un botón:** no habría nada que interpretar, pero el bróker no tiene usuario y contesta por correo. Un enlace que emite pólizas pide su propia autenticación.
- **Un estado de «cotización» separado del Expediente:** duplicaría datos, versiones y permisos, y habría que copiarlos al aceptar.
- **Que el agente devuelva la acción:** un correo podría conseguir una póliza convenciendo al modelo. Con una cita comprobada y una regla cerrada, lo peor es que acepte quien ya podía aceptar.
- **Calcular la franquicia que pida, la que sea:** el precio saldría de una extrapolación que nadie ha aprobado.

## Consecuencias

- Un Expediente aprobado puede esperar semanas. Está fuera de la Cola humana, en la pestaña «Esperando», y no cuenta como retraso.
- El Resumen del área separa las Ofertas en espera y las que no llegaron a póliza.
- La Oferta se mantiene durante su plazo aunque después se aprueben otras tarifas.
- No se avisa antes de caducar. Una respuesta posterior no reabre el Expediente: hace falta una solicitud nueva.
- La prima que una persona ajustó no se vuelve a aplicar sola si la Oferta vuelve a la cola: se aprueba de nuevo.
- Los Suplementos no llevan Oferta.
- Una respuesta automática de «fuera de la oficina» llega a una persona. Es una molestia a cambio de no ignorar ninguna respuesta.
- La evaluación con la IA simulada prueba el recorrido y los controles. No dice cuánto acierta un modelo.
