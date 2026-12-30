# Renovaciones de pólizas

## Why

Una póliza vence al año y la plataforma no hace nada: ni avisa, ni mira qué siniestros ha tenido, ni dice con qué prima
seguir. Es el trabajo más repetido de una aseguradora y falta en la vida de la póliza.

## What Changes

- **Vencimientos.** Un proceso busca cada hora las pólizas vigentes que vencen dentro del plazo de la Compañía y abre un Expediente
  de Renovación por póliza y periodo. Buscar dos veces no abre dos.
- **Siniestros.** Se cuentan los del periodo, su importe, los abiertos y los derivados a SIU, y se calcula la siniestralidad.
- **Prima.** La tarifa que rige ese día, con los datos de la póliza al día. Lo que ahora hace falta y la póliza no guarda se pide al bróker.
- **Propuesta.** Renovar igual, cambiar condiciones (recargo o Franquicia) o no renovar, según una parte nueva del Paquete de reglas,
  `renovaciones/`. Solo una Renovación sin cambios y sin dudas sale sin una persona.
- **Oferta.** Lo aprobado se ofrece al bróker con el mecanismo de la Cotización. Si acepta, el PAS guarda el periodo nuevo, que se firma y
  entra en vigor cuando acaba el anterior.
- Pantalla «Renovaciones», `/renewals`, y `./seguros renovaciones`.

Pedido por Javier el 2026-12-30. La funcionalidad no estaba en el mapa: su sección nueva, `renewals`, se aprueba con el PR.

## Decisiones de diseño

Las razones están en el [ADR 024](../../../../docs/adr/024-renovaciones.md).

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Se han decidido sin confirmar:

1. Cambiar condiciones o no renovar lo firma siempre una persona.
2. Con menos de dos meses por delante no se puede dejar de renovar, y un cambio solo vale si el tomador lo acepta.
3. La prima se recalcula entera: un ajuste hecho a mano el año anterior no se hereda.
4. Si el bróker no contesta, decide una persona; no se renueva ni se cancela por silencio.
5. Las cifras de los criterios de las dos Compañías son de ejemplo.

## Impact

Paquete de reglas, workflows (versión 16), PAS y base de datos (migración 0015), gateway, portal, CLI, tests y documentación.
