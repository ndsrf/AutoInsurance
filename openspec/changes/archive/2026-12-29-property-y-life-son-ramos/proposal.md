# Property y Life pasan a ser Ramos

## Why

Ciber se define con datos y Property y Life seguían en el código: sus campos, sus consultas y su recorrido. Una Compañía no podía cambiarlos ni dejar de
ofrecerlos sin programar, y había dos formas de hacer lo mismo.

## What Changes

- Property y Life son carpetas `ramos/property/` y `ramos/life/` en las dos Compañías, y se editan en Reglas como cualquier otro Ramo.
- La definición de un Ramo sabe expresar lo que hacían: importe asegurado con otro nombre, rechazo como propuesta, Investigación de la actividad, datos
  calculados, respuestas agrupadas, datos que se piden solo si se usan, Consultas a Catastro y a la tabla actuarial, y siniestros comunes.
- Las decisiones, los motivos y las primas son los mismos. El único texto que cambia es «Capital asegurado por encima…», que antes decía «Capital por encima…».
- Los Expedientes abiertos, las pólizas emitidas y las reglas guardadas con el formato anterior siguen valiendo, sin migrar nada.
- Un seguro de personas no puede escribirse con rechazo automático.
- Al quitar a alguien el perfil de suscripción se le quitan también los límites en los Ramos que no son Property ni Life. Antes se quedaban.

## Decisiones de diseño

Están en el [ADR 016](../../../../docs/adr/016-property-y-life-son-ramos.md).

## Límites

- Property y Life conservan su agente, su namespace, su Kill Switch y su Golden Dataset.
- Guardar un caso en el Golden Dataset sigue siendo de Property y Life con PDF.
- Un Suplemento que añade una cobertura que Property o Life no tienen se sigue aprobando como hasta ahora. En un Ramo con siniestros propios la decide una persona.

## Supuestos sin confirmar

Javier ha pedido pasar los ramos existentes a la configuración y ha autorizado adaptar los controles de calidad para este cambio, sin bajar umbrales ni quitar
casos. No ha confirmado:

1. Que una Compañía pueda retirar o renombrar Property y Life.
2. Que un criterio que ya regía sin caso de prueba no bloquee otros cambios mientras no se toque.
3. Que los Ramos salgan por orden alfabético en Equipo y en Reglas.

## Impact

Formato de los paquetes (2), workflows (versión 12), evaluaciones, gateway, portal, CLI, tests y documentación. Sin migración de base de datos.
