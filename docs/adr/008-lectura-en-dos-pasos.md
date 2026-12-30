# ADR 008: Lectura en dos pasos, con su propio Golden Dataset

## Estado

Aceptada. El [ADR 020](020-el-lenguaje-lo-entiende-la-ia.md) añade Privacidad antes y Comprobación después.

## Contexto

Un solo agente por ramo localizaba los datos en el documento y les daba valor. Para mejorar la lectura de tablas había que
cambiar a la vez los cinco agentes, y al fallar un dato no se sabía si no se había encontrado o si se había entendido mal.
El Golden Dataset solo miraba la decisión final.

## Decisión

- La **Ingesta** (`ingestion-agent`) es una para todos los ramos: devuelve el fragmento literal de cada dato. La
  **Interpretación** es el agente de cada ramo: recibe solo esos fragmentos y devuelve valor, cita y confianza.
- Entre los dos, el código descarta los fragmentos que no están en la página. Después se verifica cada cita igual que antes.
- Cada paso tiene su versión en `core.agent_versions`, con su proveedor, modelo, prompt, evaluación, promoción y Kill Switch.
- El Expediente fija la pareja al empezar. La Ingesta viaja dentro de la configuración del ramo, así que los workflows no
  cambian. Un Expediente ya abierto, sin Ingesta, sigue leyéndose en un paso.
- El **Golden Dataset de lectura** está en `backend/aip/evals/reading_dataset/`. Una versión se compara con la activa formato a
  formato, con el otro paso tal como está en marcha.
- Una evaluación vale para la pareja con la que se hizo. Si el otro paso cambia, hay que repetirla.

## Alternativas descartadas

- **Una Ingesta por ramo:** diez agentes que mantener, y localizar datos en una tabla se parece mucho en todos los ramos.
- **Elegir solo el modelo de cada paso, sin versiones:** no se sabría con qué se leyó un Expediente ni se podría bloquear.
- **Bloquear por la media:** mejorar con los correos taparía un empeoramiento con los escaneados.
- **Generar los documentos en cada evaluación:** al cambiar el generador cambiaría el examen. Son ficheros fijos.

## Consecuencias

- Leer con IA cuesta dos llamadas en vez de una. Un Formato conocido sigue sin ninguna.
- El presupuesto de tokens del ramo cubre las dos. Pausar la Ingesta deja sin IA a todos los ramos.
- Lo que la Ingesta no localiza, la Interpretación no lo ve. El informe lo atribuye a la Ingesta.
- Son pocos casos: detectan que algo empeora, no miden el acierto en producción. Con el lector simulado solo prueban el
  recorrido.
