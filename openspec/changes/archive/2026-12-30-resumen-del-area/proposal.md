# Resumen del área para los sénior

## Why

Un sénior responde del trabajo de su equipo y de las reglas de su área, pero para saber cómo va tiene que abrir la cola,
Equipo, Inspección aleatoria y Claims y Finanzas, y contar a mano. Rosa y Pablo ni siquiera tienen un indicador de cuánto se
decide sin intervención.

## What Changes

- Pantalla nueva «Resumen del área», `/dashboard`, para suscripción sénior, siniestros sénior y Finanzas sénior. Es la primera
  de su menú, así que también su pantalla de inicio. Cada sénior ve solo su área; el Superusuario elige cualquiera.
- **En las tres áreas:** lo que espera una decisión, plazos vencidos y a punto de vencer, lo más urgente con enlace al
  Expediente, parte decidida sin intervención, tiempo hasta decidir, cerrados por día, motivos por los que se llega a una
  persona y lo que ha firmado cada miembro del equipo.
- **Suscripción:** sin asignar, esperando al bróker, resultado y prima por Ramo, y Override rate.
- **Siniestros:** importe aprobado, Semáforo de fraude y derivados a SIU.
- **Finanzas:** Tope diario consumido, pagos a falta de la segunda firma, pagado con y sin firmas, y cobros en tránsito.
- Periodo de 7 o 30 días.
- `./seguros resumen` da lo mismo en JSON.

Pedido por Javier el 2026-12-30. La funcionalidad no estaba en el mapa: su sección nueva, `area-dashboard`, se aprueba con el PR.

## Decisiones de diseño

- **Las cifras salen de los Expedientes y de la auditoría,** no de una tabla nueva. No hay nada que mantener al día.
- **El área, no la Autorización, dice qué se ve.** Carlos tiene 0 en Life y ve las cifras de Life, como ya ve sus Expedientes.
- **El tiempo hasta decidir es el que se pasa en la Cola humana.** Lo que se espera al bróker no cuenta. Se da la mediana: un
  Expediente olvidado un mes no debe esconder cómo va el resto.
- **Los motivos se cuentan sin lo propio de cada Expediente.** «Lectura dudosa: cubierta» y «Lectura dudosa: suma» son el mismo,
  y así no sale ningún texto del documento. Los motivos los escribe el código o la Compañía, no el bróker.
- **De cada persona se cuentan decisiones, no velocidad.** Cada Expediente tiene una dificultad distinta.
- **Los días son los de Madrid,** como el Tope diario.
- **La pantalla no decide nada.** Enlaza a la cola, donde se comprueban el rol y la Autorización.

## Límites

- Los 60 Expedientes del histórico de muestra son de suscripción y no dicen quién los decidió: se avisa al pie del equipo.
  Siniestros y Finanzas empiezan a cero hasta que se lanza algún caso.
- El Override rate es siempre de 30 días, igual que en Inspección aleatoria y en las alertas.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier ha recibido la lista de indicadores y no ha confirmado:

1. Qué indicadores sobran o faltan.
2. Que sea la pantalla de inicio de los sénior.
3. Que se vea lo que ha decidido cada persona, con su nombre.

## Impact

Gateway, portal, CLI, tests y documentación. Sin migración ni Versión de workflow.
