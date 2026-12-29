# Reparto entre suscriptores y autorizaciones por persona

## Why

La cola de suscripción es común: nadie es responsable de un Expediente hasta que alguien lo abre. El único permiso es el rol,
así que cualquier suscriptora puede aprobar cualquier importe de cualquier ramo. Lo que decide el sistema solo no dice qué
persona responde de sus reglas, y a menudo figura a nombre de quien envió el documento.

## What Changes

- **Autorización por persona y ramo.** Cada suscriptor tiene un límite de suma asegurada en Property y otro en Life. Con 0, o sin
  límite, no puede hacer nada en ese ramo, aunque sea sénior. Un Suplemento usa el límite del ramo de su póliza.
- **Se comprueba donde se decide.** La API rechaza antes y el workflow vuelve a leer la autorización al aceptar cada acción.
  Vale el límite de ese momento, no el que hubiera al entrar en el portal.
- **Reparto.** Cada Expediente tiene un Responsable: la persona disponible, con límite suficiente y menos carga. Solo el
  Responsable decide, corrige o pide datos. La segunda firma se reparte a otra persona.
- **Reasignar.** Un sénior con autorización en el ramo puede pasarlo a otra persona que pueda llevarlo, con un motivo.
- **Responsable de las reglas.** Cada versión de agente y de producto tiene un responsable con nombre: quien la promocionó. Lo que
  se decide sin intervención figura como Sistema, con sus versiones y sus responsables.
- **En Life no se rechaza nada sin una persona.** La edad máxima y la profesión excluida pasan a ser propuestas de rechazo.
- Pantalla «Equipo» con autorizaciones, disponibilidad y carga, y `./seguros equipo` y `./seguros reasignar`.
- Versión de workflow 7.

Pedido por Javier el 2026-12-29. Son deltas de funcionalidades que ya están en el mapa.

## Decisiones de diseño

- **Autorización y rol son cosas distintas.** El rol abre la pantalla; la autorización dice en qué ramo y hasta qué importe.
- **El límite se aplica a cada firma.** Dos personas de 5 millones no suman para aprobar 10.
- **Rechazar, corregir y pedir datos** exigen autorización en el ramo, pero no un importe.
- **Carga** es la suma de los Expedientes pendientes de cada persona. Cada uno pesa más si tiene más motivos de revisión, si
  necesita dos firmas o si su plazo está cerca. A igual carga, va a quien tiene el límite más bajo, para reservar los altos.
- **El reparto es una transacción con bloqueo.** Dos Expedientes a la vez no ven la misma carga.
- **Si nadie puede llevarlo, queda sin asignar** y se ve en la cola. No se rebaja ningún límite para que avance.
- **Marcarse como no disponible no mueve los Expedientes que ya se tienen.** Los reasigna un sénior.
- **Los límites los cambia Gobierno IA,** que no suscribe, con un motivo. Nadie cambia los suyos.
- **Los Expedientes abiertos con una versión anterior** no tienen Responsable. La API sí les aplica los límites.

## Fuera

- Siniestros y Finanzas siguen con rol y 4 ojos, sin importe por persona ni reparto.
- Turnos, calendarios de vacaciones y reparto automático al volver.
