# Unir un correo sin referencia a su Expediente

## Why

Un correo solo se unía a su Expediente si llevaba nuestra referencia. Un bróker que escribe «DNI 12345678Z, no fuma» recibía un
rechazo, aunque hubiera un Expediente suyo esperando justo ese dato.

## What Changes

| El correo | Qué pasa |
| --- | --- |
| Lleva nuestra referencia | Se une, como hasta ahora |
| Coincide con un solo Expediente abierto de ese bróker, que esperaba un dato que el correo trae | Se une y lo confirma una persona |
| Coincide con varios, o con uno que no esperaba ese dato | Correos sin asignar, con los posibles |
| No coincide y es una solicitud reconocible | Abre un Expediente |
| No coincide y no se reconoce | Correos sin asignar. Antes se rechazaba |

- Pantalla nueva, «Correos sin asignar», y los comandos `./seguros correos` y `./seguros asignar-correo`.
- La referencia del Expediente la crea la plataforma. La del bróker, si la manda, se guarda aparte.
- El PAS da a cada póliza una referencia interna, además de la externa.

## Decisiones de diseño

En el [ADR 009](../../../../docs/adr/009-correos-sin-referencia.md).

## Fuera de alcance

- SFTP y las API siguen necesitando la referencia: no se busca por DNI.
- No se busca por el nombre del cliente.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier aceptó el reparto de la tabla y pidió las dos referencias de la póliza. No ha
confirmado:

1. Que la referencia externa de la póliza sea `POL-…`, y que la interna, `PAS-…`, no salga en los avisos al bróker.
2. Que la Referencia del bróker valga como el DNI: une solo si además se esperaba el dato.
3. Que una solicitud que parece repetida espere a una persona en vez de abrir otro Expediente.
4. Que un correo sin ninguna pista lo vean todos los roles que tramitan.
5. Que un correo descartado se pueda recuperar.

## Impact

Gateway, PAS, portal, CLI, tests y documentación. Migración `0010`. Sin versión de workflow: el correo unido entra como cualquier
Respuesta del bróker.
