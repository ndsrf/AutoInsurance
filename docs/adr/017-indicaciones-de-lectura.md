# ADR 017: Cada Compañía explica cómo se leen sus campos

## Estado

Aceptada. Amplía el [ADR 008](008-lectura-en-dos-pasos.md) y el [ADR 014](014-reglas-por-compania.md).

## Contexto

De un campo, la IA recibía el nombre, la etiqueta y el tipo. «La facturación es la del último año cerrado» solo cabía en el prompt de la Interpretación, que es
común a todos los ramos sin agente propio, y lo cambia Gobierno IA. Quien sabe qué significa el dato es quien escribe las reglas de ese ramo.

## Decisión

- Las Indicaciones de lectura van en el campo, dentro del Paquete de reglas: `como_leerlo`, `tambien_aparece_como`, `no_confundir_con` y `ejemplo`. Tienen su
  versión, sus 4 ojos y su vuelta atrás, como el resto de las reglas, y cada Expediente conserva las suyas.
- El código las añade debajo del campo en los dos pasos. El prompt sigue siendo de Gobierno IA y dice lo que vale para todos.
- La evaluación compara el borrador consigo mismo, con las indicaciones que rigen. Así lo que se lea distinto se debe solo a ellas y no a otro cambio de las reglas.
- Lo que no se ha podido probar no se aprueba. El lector simulado busca los otros nombres, pero no entiende una explicación ni un ejemplo: esa parte necesita un
  modelo real, igual que un prompt nuevo.
- Un nombre lleva a un solo campo. Un paquete que lo usa para dos se rechaza.

## Alternativas descartadas

- **Un prompt por ramo o por campo:** cada Compañía mantendría textos largos, con las normas de seguridad copiadas en cada uno.
- **Aprobar con un aviso lo que el lector simulado no lee:** la evaluación diría «superada» sin haber probado nada.
- **Que las indicaciones también cambien los Formatos conocidos:** los lee el código y encajan enteros. Un documento con otra etiqueta ya pasa a la IA.

## Consecuencias

- Evaluar un borrador con indicaciones nuevas lee dos veces los casos de ese ramo: con un modelo real cuesta y tarda más.
- Un Ramo o un campo nuevos no tienen casos, así que sus indicaciones no se pueden aprobar hasta que se añadan. Sin indicaciones, el ramo se aprueba como hasta ahora.
- No se ha medido con un modelo real cuánto mejoran la lectura.
- Si una instalación pasa del lector simulado a un modelo, los otros nombres aprobados antes no se han probado con él.
