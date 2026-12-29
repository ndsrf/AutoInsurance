# El superusuario gestiona los usuarios desde el portal

## Why

Las personas de la plataforma estaban escritas en el código: para añadir una, cambiarle el puesto o quitarle el acceso había que
tocar `backend/aip/reference.py`. Javier ha pedido una pantalla para que el superusuario añada, borre y edite usuarios.

## What Changes

- Pantalla nueva, «Usuarios», que solo ve el superusuario: alta, edición, borrado y recuperación. Todo queda en la auditoría.
- El superusuario deja de ser de solo lectura, pero solo para esto. Sigue sin aprobar, corregir ni configurar nada.
- Los permisos se leen en cada petición y no de la sesión: borrar a alguien o cambiar su perfil vale al momento.
- `./seguros usuarios`, con las mismas operaciones.

## Decisiones de diseño

Razonadas en [ADR 012](../../../../docs/adr/012-gestion-de-usuarios.md):

- **Borrar no elimina la fila.** Lo que hizo la persona sigue a su nombre, y se puede recuperar.
- **No se borra a quien tiene Expedientes pendientes.** Antes los reasigna un sénior.
- **Un perfil por persona,** de una lista de seis. No se combinan roles.
- **Un usuario nuevo no tiene límites.** Los fija Gobierno IA.
- **Siempre queda un superusuario:** nadie se borra a sí mismo ni cambia su propio perfil.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado las cinco decisiones de arriba, ni que la gestión de
usuarios se especifique dentro de `privacy` en vez de como funcionalidad propia.

## Impact

Gateway, Auth, Codec Server, portal, CLI, tests y documentación. Migración 0012, que añade una columna. Sin versión de workflow.
