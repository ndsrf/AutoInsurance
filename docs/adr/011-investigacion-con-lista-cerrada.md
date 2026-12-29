# ADR 011: El agente elige qué consultar, de una lista cerrada

## Estado

Aceptada.

## Contexto

Property consulta siempre lo mismo: zona, edificio y siniestros previos. Si la tarifa no reconoce la actividad, se aplicaba la tasa
de «sin clasificar» y el Expediente podía aprobarse sin que nadie supiera a qué se dedica la empresa. Lo que hay que mirar en
esos casos depende de lo que se va encontrando. `tool_allowlist` se guardaba con cada versión, pero nadie la aplicaba.

## Decisión

- Lo que siempre hace falta sigue fijo en el workflow. La **Investigación** (`research-agent`) solo empieza si la actividad se ha
  leído bien y la tarifa no la reconoce.
- Es un bucle dentro del workflow, sin LangGraph. El modelo propone una Consulta, el workflow la comprueba y la ejecuta
  como activity, y el resultado vuelve al modelo. Cada paso queda en el historial de Temporal.
- La lista de Consultas permitidas es la `tool_allowlist` de la versión del agente, fijada para el Expediente. Lo que no está en ella no se hace.
- El modelo no escribe los datos del cliente: el NIF y la dirección los pone el código. Un código CNAE solo vale si ha
  salido en una Consulta anterior.
- Hay tres máximos por versión: Consultas, tokens y tiempo. Si se agota uno, o el agente está en pausa o falla, decide una persona.
- **Las reglas concluyen.** Hay clase de tarifa si el catálogo da un solo código para la actividad declarada entera, la empresa lo
  tiene registrado y consta su ficha. Si el modelo deja de mirar algo falta un requisito y va a una persona, así que
  ninguna elección suya abarata ni acelera un Expediente.
- Un peligro, una inspección desfavorable o una actividad sin clasificar van siempre a una persona.
- Es otro agente, con su versión, su modelo, su prompt y su Kill Switch, igual que la Ingesta ([ADR 008](008-lectura-en-dos-pasos.md)).

## Alternativas descartadas

- **LangGraph:** Temporal ya guarda el estado, reintenta y espera. Con los dos, el estado de un Expediente estaría en dos sitios.
- **El bucle entero en una activity:** un fallo repetiría todas las llamadas y el historial no diría qué se consultó.
- **Que el modelo clasifique la actividad:** elegiría la tasa, y con ella el precio ([ADR 001](001-el-modelo-propone.md)).
- **Contar una búsqueda con otras palabras:** el modelo podría elegir las que dan la clase más barata. Se enseña a la persona, pero no clasifica.
- **Aplicar la lista también a lo que consulta siempre el workflow:** eso lo elige el código, no el agente.

## Consecuencias

- Cambia el comportamiento: es la Versión de workflow 8. Los Expedientes ya abiertos conservan el anterior.
- Una actividad sin clasificar ya no se aprueba sola.
- Una fuente nueva se añade a `backend/aip/lookups.py` y a la lista de una versión nueva del agente.
- Una versión nueva se examina con el Golden Dataset de Investigación, que recorre el mismo bucle y las mismas reglas. Se bloquea si
  deja sin hacer Consultas necesarias, aunque el Expediente acabe igualmente en una persona.
