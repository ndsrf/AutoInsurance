# Historial de pólizas, siniestros y pagos

## Why

Para saber qué le ha pasado a una póliza hay que abrir cada Expediente por separado y deducir qué hizo la
plataforma y qué hizo una persona. No hay ninguna pantalla que parta de la póliza. «Inspeccionar», en Inspección
aleatoria, enseña el documento, los datos y los motivos, pero no los pasos. Los siniestros y los pagos sí tienen
una lista de eventos, con un problema: la identidad viaja con el workflow, así que un paso automático aparece a nombre
de quien envió el documento o de quien decidió antes.

## What Changes

- Pantalla «Pólizas»: se busca una póliza y se ven en orden todos sus pasos, de la solicitud a los pagos.
- Cada paso dice si fue automático, de una persona (y quién) o de un tercero: bróker, firmante o banco. Los pasos
  automáticos que siguen a una decisión dicen de quién fue.
- La misma vista sustituye a la lista de eventos en suscripción, siniestros, pagos y primas, y se añade a Inspección
  aleatoria. Un siniestro y su orden de pago comparten historial.
- `./seguros historial` devuelve lo mismo en JSON.

## Decisiones de diseño

- **No se guarda nada nuevo.** El historial se compone al leer, con la auditoría, los avisos y el PAS. Sirve para los
  Expedientes que ya existen y no toca workflows ni base de datos.
- **Cuenta el tipo de evento, no el actor.** Un test obliga a clasificar cada evento nuevo de un workflow.
- **Se mantienen los permisos.** Cada rol ve los pasos de los Expedientes que ya podía abrir y se le dice cuántos quedan
  ocultos. Gobierno IA lo ve todo.

## Límites

- El PAS no guarda cuándo se rechazó una firma: ese paso sale sin fecha, al final.
- La firma y el banco son simulados. Quien pulsa «Firmar» en el simulador hace de tercero y no queda registrado.
- Los envíos que se rechazan antes de abrir un Expediente (correo suplantado, PDF dañado) no aparecen.
- Un siniestro que no llegó a leer el número de póliza no se puede asociar a ella.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado:

1. Que un suscriptor no vea los siniestros y pagos de la póliza, ni un tramitador su suscripción.
2. Que siniestro y pago compartan historial en vez de tener uno cada uno.
3. Que los cambios de configuración de un agente queden fuera: siguen en Gobierno IA.

## Impact

Gateway (dos rutas de lectura), portal, CLI, tests, glosario, mapa de funcionalidades y README. Sin cambios en
workflows, PAS, prompts ni base de datos.
