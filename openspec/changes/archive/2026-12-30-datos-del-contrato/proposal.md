# Vencimiento, pago, impuestos y personas del contrato

## Why

Toda póliza duraba 365 días porque lo decía el PAS, se cobraba de una vez y su prima no llevaba impuestos. Tampoco constaba a quién se asegura en Life ni quién cobra. Son datos que
el bróker acepta al contratar, y la Oferta no los decía.

## What Changes

- **Duración.** La solicitud puede pedir una fecha de vencimiento. Sin ella, un año. Fuera de los meses que admite la Compañía, lo ve una persona.
- **Pago.** Anual, semestral, trimestral o mensual, con el recargo de la Compañía, y la cuenta para domiciliarlo.
- **Impuestos.** Cada Compañía escribe los suyos. La Oferta separa prima neta, recargo, impuestos y total, y enseña los recibos.
- **Personas.** Persona asegurada, su NIF y beneficiarios. En Life, si no es el tomador, una persona comprueba su consentimiento.
- **PAS y cobro.** Guarda el vencimiento, los recibos, las personas y la cuenta tal como se aceptaron. Cada recibo se concilia por separado, y los impuestos van a otra cuenta contable.
- **Renovaciones.** El periodo nuevo es de un año y conserva la forma de pago, las personas y la cuenta. Una póliza de menos de un año no se renueva.

Pedido por Javier el 2026-12-30.

## Decisiones de diseño

Las razones están en el [ADR 027](../../../../docs/adr/027-datos-del-contrato.md).

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Se han decidido sin confirmar:

1. Lo que falta no se pide al bróker, salvo la persona asegurada en Life: la Oferta dice un año, pago anual y beneficiarios sin designar, y él lo acepta.
2. Los meses admitidos y los recargos por fraccionar de las dos Compañías son de ejemplo.
3. Los impuestos son los de España para la demo. Los tiene que comprobar una asesoría fiscal.
4. Los beneficiarios son un texto, sin porcentajes.
5. No se cobra solo: los recibos se concilian cuando llega el justificante. No hay remesas ni avisos de impago.

## Impact

Paquete de reglas, workflows (versión 17), PAS y base de datos (migración 0017), gateway, portal, CLI, tests y documentación.
