# ADR 030: Un modelo canónico en medio, y un adaptador por estándar

## Estado

Aceptada. Aplica a los envíos de datos lo que el [ADR 029](029-herramientas-de-la-compania.md) decidió para las Consultas.

## Contexto

La plataforma entendía PDF, correos y su propio JSON, y no contaba nada a nadie fuera. En España, las aseguradoras mandan a sus mediadores pólizas, recibos y siniestros en EIAC, a menudo a través de CIMA. Los brókeres
grandes usan datos con semántica de ACORD, y casi todos tienen algo propio. Programar cada formato en el núcleo lo ataría a todos.

## Decisión

- **El núcleo se traduce a un solo modelo, el CDR.** EIAC y los traductores remotos parten de él. Es un esquema nuestro, estricto, que toma nombres e ideas del
  [Core Data Record](https://www.lloyds.com/conducting-business/requirements-and-standards/core-data-record). No es el esquema oficial.
- **Los hechos se anotan en una Bandeja de salida,** en la transacción en la que ocurren, desde el PAS y la proyección de los Expedientes. Los workflows no cambian, así que no hay versión nueva ni historiales que grabar.
- **Obliga la firma, no la emisión.** Una póliza sale cuando se firma. Un cobro anterior a la firma sale con ella.
- **Un lote es de una aseguradora, un bróker, un bloque y un día.** Sin movimientos no hay fichero. Relanzarlo no repite nada, porque cada movimiento sabe en qué lote salió.
- **Un movimiento malo no detiene a los buenos.** Va a un lote rechazado, con el motivo, y no se reintenta solo: cada noche daría el mismo error. Se vuelve a mirar con `--reintentar`.
- **Los códigos de la DGSFP son de la Compañía** y están en `integraciones.yaml`. Uno que falta rechaza el movimiento, o va como no informado si EIAC lo admite. Nunca se supone.
- **Un traductor remoto es un servicio del cliente y un fichero de sus reglas,** con las mismas garantías que una Herramienta: servidor autorizado, clave fuera de las reglas, sin redirecciones, y evaluación que lo llama de
  verdad. Lo aprueba Gobierno IA, porque decide a dónde salen los datos.
- **De quién es una solicitud lo dice la sesión,** no lo que contesta el traductor.
- **CIMA es un transporte más.** Hoy es una carpeta con un acuse simulado, detrás de `TransportConnector`.

## Alternativas descartadas

- **Generar EIAC desde el PAS, sin modelo en medio:** el siguiente formato volvería a leer las tablas del PAS.
- **Emitir los eventos desde los workflows:** exigiría una versión nueva, y la firma y el cobro no siempre pasan por uno.
- **Rechazar el fichero entero por un movimiento:** el bróker se quedaría sin los demás por un dato ajeno.
- **Copiar el esquema oficial del CDR de ACORD:** tiene licencia, está pensado para el mercado de Londres y no trae los códigos españoles.

## Consecuencias

- **El XML cumple los XSD oficiales de EIAC 07.1,** que [CIMA publica](https://www.cimaseg.es/mundo-eiac/). Hay una copia literal en `backend/aip/interop/adapters/eiac_v07_1/`, y cada fichero se valida con ella
  antes de entregarlo. Una versión nueva del estándar es otra carpeta. Queda por decidir con CIMA qué versión se usa: las que funcionan hoy parten de la 06, que tiene sus propios XSD.
- **Cumplir el XSD no es cumplir toda la norma.** La documentación pide datos que la plataforma no tiene: el domicilio y el sexo del tomador y el importe de la comisión, que va sin cifra. El riesgo va en `OtrosRiesgos`,
  que vale para todos los ramos, y no en la estructura propia de cada uno. CIMA puede rechazar un fichero por esto. Los apellidos se sacan del nombre completo, así que pueden salir mal.
- Lo que se envía a un servicio ajeno queda fuera del Crypto-shredding. Los lotes de EIAC tampoco se borran: son el contrato, que el PAS conserva igual.
- La migración 0018 añade el esquema `interop`. Lo firmado antes de instalarla no sale: no hay carga inicial de cartera.
- Una instalación que ya funcionaba no exporta nada hasta que añada `integraciones.yaml` en Reglas.
- Una Renovación firmada que después cambia un Suplemento conserva el Recibo ya exportado. La diferencia sale con el Recibo del Suplemento.
