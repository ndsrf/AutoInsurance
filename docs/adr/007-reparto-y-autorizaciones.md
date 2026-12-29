# ADR 007: Reparto y autorizaciones por persona

## Estado

Aceptada.

## Contexto

La cola de suscripción era común y el rol era el único permiso: cualquier suscriptora podía aprobar cualquier suma de
cualquier ramo. Además, lo que se decidía sin intervención no decía qué persona respondía de sus reglas.

## Decisión

- **El rol abre la pantalla; la Autorización dice qué se puede decidir.** Es un límite por persona y área:
  suma asegurada en Property y en Life, importe a pagar en siniestros, transferencia en pagos y prima en cobros. Con 0 no se
  puede hacer nada en esa área, tampoco un sénior.
- **Se comprueba dos veces.** La API responde 403 y el workflow lee el límite otra vez al aceptar cada acción y lo
  comprueba antes de emitir, pagar o registrar. Vale el límite de ese momento.
- **Cada firma cubre la suma entera.** Dos personas de 5.000.000 EUR no aprueban 10.000.000 EUR. En pagos, igual.
- **En un cobro cuenta la mayor cantidad** entre la prima esperada y la recibida: aceptar de menos también es decidir.
- **Un Expediente de suscripción tiene un Responsable, y solo él actúa.** Es la persona disponible con límite suficiente y menos Carga. A
  igual Carga, la de límite más bajo, para reservar los altos. El reparto va en una transacción con bloqueo.
- **La Carga** suma por Expediente pendiente: 1, más hasta 3 por motivos de revisión, 2 si pide dos firmas y 2 si vence en
  menos de una hora, o 3 si ya ha vencido.
- **Si nadie puede, queda sin asignar.** El sistema no rebaja ningún límite. Un sénior autorizado puede reasignar.
- **Los límites los fija Gobierno IA,** que no decide Expedientes, con un motivo.
- **Una decisión automática es del Sistema,** con sus versiones de reglas y el Responsable de cada una: quien la promocionó.
- **En Life el sistema aprueba, pero no rechaza.** Una exclusión es una propuesta que decide una persona.
- El comportamiento es la Versión de workflow 7. Un Expediente anterior no tiene Responsable; la API sí le aplica los límites.

## Alternativas descartadas

- **Guardar el límite en la sesión:** seguiría valiendo hasta 8 horas después de quitarlo.
- **Que cualquiera con límite pueda decidir:** deja sin sentido el reparto y nadie responde del plazo.
- **Repartir por turnos:** no ve que un Expediente difícil ocupa más que tres sencillos.
- **Poner a una persona como autora de lo automático:** la auditoría diría que alguien miró lo que nadie miró.
- **Límites en el Registro de producto:** un permiso de una persona no es una condición del producto.

## Consecuencias

- Quien está ausente conserva lo suyo hasta que un sénior lo reasigna. No hay calendario de turnos.
- Los pesos de la Carga son un punto de partida, sin medir con tiempos reales.
- Si solo una persona tiene límite para una suma con 4 ojos, tras su firma el Expediente queda sin asignar.
- No hay 4 ojos para cambiar un límite. Queda en la auditoría.
- Siniestros y Finanzas atienden su cola entre todos, sin Responsable. Si nadie tiene límite para un importe, el Expediente
  espera a que Gobierno IA amplíe alguno; el portal lo avisa al abrirlo.
