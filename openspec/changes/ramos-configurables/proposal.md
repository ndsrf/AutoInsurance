# Ramos configurables, con Ciber como primero

## Why

Property y Life están escritos en el código: workflow, clasificación, agente, permisos, PAS y pantallas. Vender otro ramo, como Ciber, exige
programar en todos esos sitios. Las reglas por compañía sacan del código los criterios, la prima y los campos, pero no crean ramos.

## What Changes

1. Un **Ramo configurable** se define con datos: campos, criterios, prima, coberturas con su sublímite, Franquicia, Consultas, tipos de daño, documentos
   que exige cada uno, pistas para reconocer sus solicitudes, límites y casos de prueba.
2. Un solo workflow de suscripción sirve para todos. Lee la definición al empezar y la conserva hasta que el Expediente se cierra.
3. La Clasificación reconoce las solicitudes de los ramos activos, y el Agente de extracción lee sus campos con las mismas comprobaciones de cita.
4. Los siniestros usan los tipos de daño, coberturas, sublímites y documentos exigidos del ramo de la póliza. Fraude, 4 ojos, tope diario y Kill
   Switch no cambian y ninguna definición puede quitarlos.
5. Un ramo no se activa sin superar sus casos de prueba, que son obligatorios, ni sin que lo apruebe una persona distinta de quien lo escribió.
6. Quién puede aprobar en el ramo, y hasta cuánto, se fija con las Autorizaciones que ya existen. Un ramo nuevo nace con límite 0 para todos.
7. **Ciber** se entrega definido así. Un segundo ramo de prueba, solo en los tests, comprueba que no hace falta código.

Property y Life no cambian: ni su workflow, ni sus decisiones, ni sus primas.

## Lo que sigue necesitando código

- Una fuente externa nueva: se añade una vez a `backend/aip/lookups.py`, y después la elige cualquier ramo.
- Un proceso con otros pasos, como una auditoría técnica antes de emitir.
- Que el PAS real de la compañía admita el ramo.

## Fuera de alcance

- Pasar Property y Life a esta definición.
- Franquicias en horas para la pérdida de beneficios: la Franquicia es un importe.
- Suplementos que cambien algo más que la suma y las coberturas: los decide una persona.

## Supuestos sin confirmar

Javier aceptó la propuesta: ramo genérico, Ciber como primera prueba con sus siniestros, y Property y Life sin tocar. No ha confirmado:

1. Los campos, criterios, tasas y límites de Ciber: son ficticios.
2. Que un ramo nuevo nazca con límite 0 para todos.
3. Que un siniestro sin un documento exigido pase a una persona, en vez de rechazarse.

## Depende de

El cambio de las reglas por compañía, que trae el motor de reglas, los paquetes y los campos propios. Este cambio no crea otro motor.
