# Registro de producto: tarifas, coberturas y franquicia versionadas

## Why

Las tasas por actividad, los recargos, las coberturas incluidas y la franquicia de 150 EUR están escritas en
`rules/underwriting.py` y `workflows/underwriting.py`. Cambiar un precio exige tocar código y volver a desplegar, y una
póliza no dice con qué tarifa se calculó.

Además, el código supone datos que faltan: en un Suplemento de Life sin edad en la póliza calcula con 40 años, y en una
solicitud sin el dato de fumador calcula como no fumador.

## What Changes

- **Registro de producto.** Property y Life tienen cada uno sus versiones, con tasas por actividad, factores,
  coberturas incluidas y franquicia. El ciclo es el de los agentes: borrador, evaluación y promoción. Una versión no se
  edita.
- **Es una decisión de negocio.** Crea, evalúa y promociona quien tiene el rol de suscripción sénior (Carlos).
  Gobierno IA puede consultarlo.
- **La evaluación compara.** Repite los casos del Golden Dataset del ramo con la tarifa vigente y con la del borrador, y
  enseña las dos primas. Bloquea si una decisión cambia más de lo admitido o si se aprueba solo un caso que debía ver
  una persona.
- **La versión se fija y se guarda.** Un Expediente usa la versión activa al empezar. La póliza guarda en el PAS la
  versión con la que se calculó, y un Suplemento usa la de su póliza, no la vigente.
- **Un dato que falta se pide.** Sin alguno de los datos de la tarifa no hay prima: el Expediente espera a una
  persona, que lo introduce, y entonces se calcula.
- Pantalla `/product`, `./seguros producto` y Versión de workflow 3. Los Expedientes abiertos de las versiones 1 y 2
  terminan como empezaron.
- La versión `v1` contiene los mismos valores que había en el código: ninguna prima cambia al actualizar.

Funcionalidad nueva, `product-registry`, con su sección en `docs/feature-map.md`. Deltas en `underwriting` y
`endorsements`. Las decisiones están en [ADR 006](../../../../docs/adr/006-registro-de-producto.md).

## Fuera de alcance

- La estructura de la tarifa: los tramos de antigüedad, el límite de índice de masa corporal y el orden del cálculo
  siguen en el código. Se versionan los valores.
- El apetito: actividades y profesiones excluidas.
- Modo Shadow, fecha de entrada en vigor futura y vuelta directa a una versión retirada. Para volver se crea un
  borrador con los valores anteriores.
- Recalcular pólizas ya emitidas.
- La mortalidad de una edad que no está en las tablas actuariales: se sigue calculando con un 5 por mil y el Expediente va
  siempre a una persona. No es un dato que se pueda pedir.
- Umbrales de los agentes, que siguen en Gobierno IA.

## Supuestos sin confirmar

Javier pidió la especificación y la implementación juntas, tras leer la propuesta en el chat. No se ha hecho la
entrevista de `grill-with-docs` y no ha confirmado expresamente:

1. Que lo gestione suscripción sénior y no Gobierno IA, y que baste una persona para promocionar.
2. Que un Suplemento use la tarifa de su póliza y no la vigente.
3. Que la evaluación enseñe cuánto cambia la prima sin poner un máximo.
4. Que las pólizas anteriores al registro, sin versión, se traten como `v1`.
5. Que la edad o el dato de fumador que una persona introduce en un Suplemento sirva para calcular, sin escribirse en
   la póliza.

## Impact

Reglas, workflows de suscripción, PAS, migración Alembic `0003`, bootstrap, gateway, CLI, portal, tests y
documentación. Sin cambios en prompts, evals ni umbrales.
