# ADR 014: Las reglas son datos de cada Compañía

## Estado

Aceptada. Sustituye el [ADR 006](006-registro-de-producto.md) para los Expedientes nuevos. Desde el [ADR 029](029-herramientas-de-la-compania.md), Gobierno IA aprueba las Herramientas.

## Contexto

El software se puede vender a varias Compañías. Los criterios, la fórmula de la prima y los límites estaban en el código, así que dos clientes
tendrían las mismas reglas, y cambiar una exigía desplegar.

## Decisión

- Un **Paquete de reglas** es una carpeta de ficheros YAML con las reglas de una Compañía: criterios, fórmula, límites, Campos propios y casos. Está
  fuera de `backend/`. En la demo hay dos en `companias/`; `COMPANIES_DIR` permite tenerlos en otro repositorio.
- Una instalación es de una Compañía (`COMPANY`) y tiene su propia base de datos. Arrancar con otra sobre la misma base falla.
- Los ficheros solo dan la versión `v1`. Después manda la base de datos, y se pueden exportar cuando se quiera.
- Las reglas no son un lenguaje de programación. Un criterio compara datos de un catálogo cerrado y da un resultado de una lista; la fórmula es una
  lista de tasas, factores e importes. Así se validan enteras, se enseñan en formularios y se explican.
- El producto conserva los controles que nadie puede quitar: están en `backend/aip/rules/company.py`, no en el paquete.
- Un dato es obligatorio si lo usa la fórmula o un criterio. Un Campo propio lleva su pregunta y puede limitarse a unos riesgos. Los nombres de los campos
  llegan a la Lectura y a la petición al bróker desde la Versión de reglas que tiene fijada el Expediente.
- Una **Versión de reglas** aprobada no se cambia ni se borra, y un disparador de la base de datos lo impide. Volver atrás crea una versión nueva.
- El Expediente fija su versión al empezar, y la conserva hasta que se cierra. Un sénior puede pasarlo a la que rige, con un motivo: se recalcula y las firmas
  se anulan. No se hace solo ni en bloque. Un pago no cambia nunca de reglas.
- Una póliza emitida conserva sus precios. Un Suplemento usa los precios de su póliza y los límites que rigen ese día.
- Una versión cubre todas las partes. La aprueba, parte a parte, quien responde de cada una, y nunca quien la ha escrito o editado: el sénior de suscripción, el de
  siniestros o el de Finanzas. Gobierno IA puede escribirlas, pero no aprobarlas.
- La Redacción de reglas (`rules-agent`) lee un manual y propone. El código descarta lo que no lleva una cita literal, y una persona elige.

## Alternativas descartadas

- **Una clase de Python por Compañía:** vuelve a mezclar las reglas del cliente con el producto y exige programar para cambiar un número.
- **Un motor de reglas de propósito general:** admite más de lo que se puede validar, explicar o enseñar en un formulario.
- **Varias Compañías en una instalación:** un error de filtrado enseñaría a una las reglas o los clientes de otra.
- **Pasar los Expedientes abiertos a la versión nueva al aprobarla:** cambiaría la prima ya comunicada y dejaría firmas sobre otra cosa.
- **Una versión por ramo:** habría que saber qué combinación regía cada día. Con una sola, un número lo dice todo.

## Consecuencias

- Una operación nueva en la fórmula, como una tabla de dos entradas, sigue siendo un cambio de código.
- Las Versiones de workflow de la 1 a la 9 siguen usando `backend/aip/products.py`, el Registro de producto y los límites guardados en cada agente. Cuando no
  queden Expedientes ni pólizas suyas se podrán retirar.
- Una tarifa cambiada en el Registro de producto no se traslada: el arranque lo avisa y se vuelve a poner en «Reglas».
- La evaluación detecta decisiones que cambian, no si un precio es rentable.
