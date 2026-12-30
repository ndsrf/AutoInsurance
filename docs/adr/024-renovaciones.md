# ADR 024: Renovaciones, un Expediente por póliza y vencimiento

## Estado

Aceptada. Amplía el [ADR 014](014-reglas-por-compania.md) y usa la Oferta del ADR 023.

## Contexto

Una póliza vence al año. Hay que decidir si se sigue, con qué prima y con qué condiciones, a tiempo de avisar al tomador. La ley marca dos meses para que la
aseguradora se oponga a seguir o comunique un cambio (artículo 22 de la Ley de Contrato de Seguro).

## Decisión

- **Un proceso busca los vencimientos cada hora** y abre un Expediente. Su identificador sale de la póliza y del año en que vence (`REN-2027-1001`), así que buscar dos veces no abre dos.
- **`RenewalWorkflow` hereda de la suscripción:** mismos campos, Consultas, tarifa, agentes, reparto y firmas del Ramo. Cambia de dónde salen los datos, que es la póliza, y en qué acaba.
- **La prima se calcula entera con la tarifa vigente,** no con un porcentaje sobre la anterior. Se respetan la Franquicia que eligió el tomador y las coberturas que añadió un Suplemento.
- **Los siniestros del periodo son los de la plataforma,** por la fecha en que ocurrieron. La fuente externa puede ir por detrás: cuenta el mayor de los dos, no la suma.
- **Los criterios son de la Compañía,** en `renovaciones/` de su Paquete de reglas: cuándo se busca, cuánto puede moverse sola la prima, y cuándo se cambian condiciones o no se renueva.
  La sección es opcional: sin ella, no se tramitan renovaciones.
- **Lo que ningún paquete quita,** en `backend/aip/rules/renewals.py`: solo sale sin una persona una renovación sin cambios de condiciones ni dudas; con menos de dos meses no se puede dejar de renovar;
  y si la propuesta es no renovar, aprobarla exige un motivo.
- **Nada cambia hasta que el bróker acepta.** Usa el mismo mecanismo que una solicitud. La Oferta nunca vale más allá del vencimiento.
- **El silencio va a una persona.** No renueva ni da de baja a nadie.
- **Si la póliza cambia entre la Oferta y el sí,** no se renueva con lo ofrecido: una persona la vuelve a ofrecer.
- **El PAS guarda el periodo nuevo aparte,** en `pas.renewals`, y lo aplica cuando empieza, si está firmado. El anterior queda guardado: un siniestro se comprueba con las condiciones del día en que ocurrió.

## Alternativas descartadas

- **Emitir una póliza nueva cada año:** rompe el Historial, los siniestros y los cobros, que van por el número de póliza.
- **Un temporizador en cada póliza:** un proceso abierto durante un año por cliente, y las pólizas anteriores a esta versión no lo tendrían.
- **Renovar por defecto si nadie contesta:** es lo habitual en el mercado, pero aquí la plataforma cobraría sin un sí. Es una decisión de negocio que se puede tomar después.

## Consecuencias

- Versión de workflow 16 y migración 0015.
- Un ajuste de prima hecho a mano el año anterior no se hereda: si se quiere mantener, se vuelve a firmar.
- Si la Compañía ha retirado el Ramo, la propuesta es no renovar. Quien decida lo contrario ve la prima con las reglas de la póliza.
- Una instalación que ya funcionaba no tiene la sección: se importa y se aprueba como cualquier cambio de reglas.
- Un sénior puede ver cómo cambiarían las renovaciones recientes con unas reglas nuevas, como con las solicitudes.
