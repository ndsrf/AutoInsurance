# ADR 009: Correos sin referencia

## Estado

Aceptada.

## Contexto

Los brókeres contestan a menudo sin la referencia del Expediente, con el DNI del cliente y el dato. Ese correo se rechazaba. Unirlo solo por
el DNI es peligroso: un cliente puede tener varios Expedientes, y un DNI mal escrito puede ser el de otra persona.

## Decisión

- `backend/aip/rules/matching.py` decide con código, sin IA, entre unir, abrir un Expediente o esperar a una persona.
- Para unir hacen falta tres cosas: mismo bróker, un único Expediente abierto que coincida y que esperase un dato que el correo trae.
- La **Referencia del bróker** es otra pista con las mismas condiciones. Si contradice la guardada, no se une.
- Lo demás es un **Correo sin asignar** (`core.mails`). El remitente ya ha pasado los controles, así que no se rechaza.
- El correo unido entra como una Respuesta del bróker: una persona confirma sus datos. La auditoría guarda el motivo.
- La referencia de la plataforma sigue siendo la única que une sin más pistas.
- El **PAS** crea la Referencia interna de la póliza con su propia secuencia. La externa sigue siendo la clave en toda la plataforma.

## Alternativas descartadas

- **Unir por DNI sin mirar si se esperaba algo:** cambiaría el Expediente equivocado sin que nadie lo notase.
- **Que un modelo elija el Expediente:** no se podría explicar ni repetir.
- **Buscar por nombre:** hay nombres repetidos y mal escritos.
- **Usar la referencia del bróker como identificador:** dos brókeres pueden usar la misma y uno puede repetirla.
- **Un Expediente provisional por cada correo dudoso:** ensuciaría indicadores, reparto y plazos.

## Consecuencias

- Alguien tiene que atender la bandeja. El menú enseña cuántos correos esperan, pero no hay plazo ni alerta.
- Los Expedientes posibles se buscan al llegar el correo. Si el Expediente se está leyendo todavía, no aparece: se une escribiendo su referencia.
- Un correo sin ninguna pista lo ven todas las áreas que tramitan.
