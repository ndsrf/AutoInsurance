# Límites por persona en siniestros y Finanzas

## Why

Solo la suscripción tiene límites por persona. Cualquier tramitadora puede aprobar un siniestro de cualquier importe, y dos
firmantes cualesquiera de Finanzas, un pago de cualquier importe.

## What Changes

- **Autorización por persona y área.** A los ramos de suscripción se suman siniestros, pagos y primas. Con 0, o sin límite, no se
  puede hacer nada en esa área.
- **Qué importe cuenta.** En siniestros, lo que se va a pagar, ya descontada la Franquicia. En pagos, la transferencia entera en
  cada una de las dos firmas. En primas, la mayor cantidad entre la prima esperada y la recibida.
- **Se comprueba en los mismos sitios** que en suscripción: la API, el workflow al aceptar cada acción y el workflow otra vez
  antes de pagar o registrar.
- La pantalla «Equipo» y `./seguros equipo` muestran las cinco áreas. Cada persona ve a quienes comparten su rol.
- Pausar un agente exige Autorización en su área, también en siniestros y Finanzas.
- Entra en la Versión de workflow 7, que todavía no se ha publicado.

Pedido por Javier el 2026-12-29. Son deltas de funcionalidades que ya están en el mapa.

## Decisiones de diseño

- **Límites, pero no reparto.** Se pidió un sistema parecido para los límites. Las colas de siniestros y de Finanzas siguen siendo de
  todo el equipo: decide quien tenga límite, sin Responsable.
- **Rechazar, derivar a SIU, corregir y pedir datos** exigen un límite mayor que 0, pero no que cubra el importe.
- **En una prima cuenta la cantidad mayor.** Aceptar 100 EUR de una prima de 3.200 EUR también decide sobre lo que falta.
- **Pagos y primas son áreas distintas,** aunque las lleve el mismo rol: una persona puede tener 0 en una de ellas.
- **Dos personas de ejemplo más:** un responsable de siniestros y un tesorero. Sin ellas, los importes altos no tendrían
  quien los aprobara o quien pusiera la segunda firma.

## Fuera

- Reparto por carga, disponibilidad y reasignación en siniestros y Finanzas.
- Límites distintos por tipo de siniestro.
