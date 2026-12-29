# ADR 012: Gestión de usuarios

## Estado

Aceptada.

## Contexto

Los usuarios estaban escritos en el código y el superusuario era de solo lectura. Hace falta que el superusuario los añada, edite y
borre desde el portal, sin que eso le sirva para aprobar nada. La sesión dura 8 horas y llevaba dentro los roles.

## Decisión

- **El superusuario gestiona usuarios y nada más.** No decide Expedientes ni fija límites.
- **Dar de alta no autoriza.** La persona nueva entra sin límites: hasta que Gobierno IA le fija uno, no puede decidir ([ADR 007](007-reparto-y-autorizaciones.md)).
- **Un perfil por persona,** de la lista `PROFILES` de `backend/aip/security/access.py`. Al dejar un área se pierden sus límites.
- **Borrar es marcar la fila** con una fecha. La persona no entra, no recibe Expedientes y no tiene Autorización, pero la auditoría, las
  firmas y las versiones que promocionó siguen teniendo su nombre. Se puede recuperar, y su usuario no se reutiliza.
- **Con Expedientes pendientes a su cargo no se borra** ni se pasa a otra área: solo su Responsable puede decidirlos. Antes los reasigna un sénior.
- **Los permisos se leen en cada petición,** al verificar la sesión, en el gateway y en el Codec Server.
- **Siempre queda un superusuario.** Nadie se borra ni cambia su propio perfil, y los cambios van de uno en uno.

## Alternativas descartadas

- **Eliminar la fila:** lo que decidió quedaría sin nombre, y el arranque volvería a crear a las personas de la demo.
- **Reasignar solos los Expedientes al borrar:** el superusuario estaría repartiendo trabajo, y puede que nadie más tenga límite suficiente.
- **Elegir roles sueltos:** alguien podría tramitar un siniestro y firmar su pago, o decidir y fijarse el límite.
- **Esperar a que caduque la sesión:** quien se ha borrado podría firmar durante 8 horas.

## Consecuencias

- Cada petición con sesión hace una lectura más en la base de datos.
- El superusuario puede crear a alguien de Gobierno IA, que sí fija límites. Queda en la auditoría, pero no hay 4 ojos para un alta.
- Las versiones de reglas que promocionó una persona borrada siguen a su nombre hasta que alguien promociona otra.
- El CLI y `make demo` leen con `super.lectura`: si otro superusuario lo borra, dejan de funcionar hasta recuperarlo.
