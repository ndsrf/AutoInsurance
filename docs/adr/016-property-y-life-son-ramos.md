# ADR 016: Property y Life también son definiciones

## Estado

Aceptada. Sustituye la alternativa descartada en el [ADR 015](015-ramos-configurables.md) de dejar Property y Life aparte.

## Contexto

Property y Life tenían sus campos, sus consultas y su recorrido en el código, y Ciber en una carpeta. Había dos formas de hacer lo mismo, y una Compañía no
podía cambiar un campo de Property ni dejar de ofrecer Life sin programar.

## Decisión

- Property y Life son `ramos/property/` y `ramos/life/` en el paquete de cada Compañía. Las reglas ya no preguntan por ninguno de los dos; solo
  queda el control de los seguros de personas, más abajo.
- Lo que hacían y un Ramo no sabía expresar se ha añadido a la definición, y lo puede usar cualquiera:

  | En la definición | Para qué lo usan |
  | --- | --- |
  | `suma` | Life limita por capital, no por suma asegurada |
  | `rechazo: propuesta` | En Life ningún rechazo sale sin una persona |
  | `investigacion` | Property investiga una actividad que la tarifa no reconoce |
  | `calculados` | Años de diferencia con Catastro, y si se declaran antecedentes |
  | `agrupa` en un campo | «Rociadores automáticos» y «BIE» en la tarifa de Property |
  | `si_falta: si_se_usa` y tipo `entero` | Pedir la cubierta o la edad solo mientras alguna regla las use |
  | Consultas `catastro` y `mortalidad`, y distancia a los bomberos | Las que hacían sus workflows. `mortalidad` pregunta con dos datos |
  | `siniestros` opcional | Los de Property y Life siguen las reglas comunes de la Compañía |

- El control de los seguros de personas es del producto: un Ramo `life`, o cualquiera que consulte `mortalidad`, no se puede escribir con rechazo automático.
- El paquete pasa a `formato: 2`. Las versiones guardadas no se tocan: `backend/aip/rulebook_v1.py` las traduce al leerlas, y también las carpetas antiguas
  que se importen.
- Versión 12 de los workflows. Los Expedientes nuevos de Property y Life usan `LineUnderwritingWorkflow` en el namespace que ya tenían, con su mismo agente, sus
  límites y su Kill Switch. Los abiertos terminan en el workflow con el que empezaron.
- Una póliza anterior a los Paquetes de reglas sigue usando la tarifa del Registro de producto.

## Alternativas descartadas

- **Migrar las reglas guardadas en la base de datos:** cambiaría versiones aprobadas y su huella. Traducirlas al leer no toca lo que alguien firmó.
- **Quitar ya los workflows antiguos:** dejaría a medias los Expedientes abiertos. Se podrán retirar cuando no quede ninguno.
- **Pasar Property y Life al agente y al namespace comunes:** perderían su Kill Switch, su historial de evaluaciones y su Golden Dataset, sin ganar nada.
- **Copiar las reglas de siniestros dentro de cada Ramo:** la misma cifra estaría escrita dos veces.

## Consecuencias

- Una Compañía puede cambiar, renombrar o retirar Property y Life como cualquier otro Ramo.
- Cada criterio de Property y de Life que se añada o se cambie necesita su caso. Los que ya regían sin caso no bloquean otros cambios.
- Un Suplemento ya no vuelve a consultar la siniestralidad: el cliente es el mismo y no cambia la variación de prima.
- Guardar casos en el Golden Dataset y los documentos de prueba siguen siendo de Property y Life, que son los que tienen agente propio.
