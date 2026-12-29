# ADR 006: Registro de producto

## Estado

Sustituida por el [ADR 014](014-reglas-por-compania.md) para los Expedientes nuevos. Sigue vigente para los de las Versiones de workflow 3 a 9 y
para las pólizas calculadas con ellas.

## Contexto

Las tarifas, las coberturas incluidas y la Franquicia estaban en el código. Cambiar un precio exigía desplegar y una
póliza no decía con qué tarifa se había calculado.

## Decisión

- Property y Life tienen cada uno sus versiones en `core.product_versions`: tasas por actividad, factores, coberturas y
  Franquicia. Una versión no se edita: un cambio es un borrador que se evalúa y se promociona.
- El registro es aparte del de agentes. Un precio es una decisión de negocio: lo cambia suscripción sénior, y promocionar
  un umbral no arrastra una tarifa.
- Se versionan los valores, no la fórmula. El Motor de reglas recibe la versión como dato y sigue siendo una función pura.
- El Expediente fija la versión activa al empezar. La póliza la guarda, y un Suplemento usa la de su póliza: cambiar la
  tarifa no altera un contrato en vigor.
- Sin un dato que la tarifa necesita no hay prima. Se pide a una persona.
- `v1` está en `backend/aip/products.py` con los valores que había en el código. La usan también los Expedientes de las
  Versiones de workflow 1 y 2 y las pólizas sin versión, así que **no se edita**: un precio nuevo es otra versión.

## Alternativas descartadas

- **Añadir las tarifas a los umbrales del agente:** mezcla quién decide un precio con quién vigila un modelo.
- **Un fichero de configuración en el repositorio:** deja historial, pero sigue exigiendo desplegar.
- **Calcular los Suplementos con la tarifa vigente:** cambiaría el precio de lo ya contratado sin renovarlo.
- **Bloquear una subida o bajada de prima por encima de un porcentaje:** el límite sería inventado. La evaluación enseña
  la variación y decide una persona.

## Consecuencias

- La evaluación usa los casos del Golden Dataset, que son pocos: detecta una decisión que cambia, no si el precio es
  rentable.
- Una tarifa demasiado barata puede superar la evaluación. Quien promociona debe mirar la columna de variación.
- Cambiar la fórmula, por ejemplo un tramo de antigüedad nuevo, sigue siendo un cambio de código con su Versión de
  workflow.
