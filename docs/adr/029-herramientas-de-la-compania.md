# ADR 029: Una Compañía añade sus consultas con un servicio suyo

## Estado

Aceptada. Amplía las Consultas del [ADR 015](015-ramos-configurables.md) y cambia una línea del [ADR 014](014-reglas-por-compania.md): Gobierno IA aprueba ahora una parte de las reglas.

## Contexto

Un Ramo elegía entre las cinco Consultas del producto. Cualquier otra fuente había que programarla en `backend/`, así que un cliente dependía de nosotros para conectar su propio sistema.

## Decisión

- **Una Herramienta es un servicio web del cliente y un fichero que lo describe.** La plataforma no ejecuta código suyo: llama a una dirección con lo que declara `recibe` y comprueba lo que vuelve.
- **El fichero va dentro del Paquete de reglas,** en `herramientas/<id>.yaml`. Así hereda lo que ya había: versiones, evaluación, 4 ojos, exportación y que cada Expediente conserve la suya.
- **Aporta datos, no decisiones.** Lo que contesta es un dato más para los criterios y la prima. No admite textos libres, porque habría que interpretarlos.
- **«No me consta» y «no contesto» son distintos.** Lo primero lo resuelve `si_no_consta`. Lo segundo lo ve siempre una persona, y ninguna regla lo cambia.
- **Hacen falta dos permisos.** Las reglas dicen a qué dirección se llama, y `TOOL_HOSTS`, en el servidor, a cuáles se puede. Unas reglas aprobadas por error no envían datos a cualquier sitio.
- **La contraseña no está en las reglas,** que se exportan y las ve mucha gente. Está en `TOOL_KEY_<ID>`.
- **La aprueba Gobierno IA,** porque decide a dónde salen los datos. Si un Ramo la usa, también su sénior, porque cambia lo que decide ese Ramo.
- **Al evaluar un borrador se llama de verdad** a las Herramientas que cambian, con ejemplos ficticios. Si no contestan lo que dice el fichero, no se puede aprobar.
- **Con el id de una Consulta del producto, la sustituye.** La Compañía A usa así Catastro, que sirve de plantilla. La B sigue con la del producto.

## Alternativas descartadas

- **Un plugin de Python dentro del worker:** un fallo o un descuido suyo tendría las credenciales y los datos de toda la plataforma.
- **MCP:** está pensado para que un modelo elija qué herramienta usar. Aquí la elige la definición del Ramo y se usa siempre.
- **Guardarlas aparte, en su propia tabla:** habría que repetir las versiones y la aprobación, y un Expediente podría acabar con una combinación que nadie probó.

## Consecuencias

- Sin migración ni versión nueva de workflow: unas reglas sin Herramientas hacen lo mismo que antes y conservan su huella.
- La Investigación, el PAS, el banco y el Semáforo de fraude siguen siendo código.
- Los datos personales que se envían salen de la plataforma. El Crypto-shredding no llega al servicio del cliente.
- Al calcular qué Expedientes cambiarían no se llama a nadie: se usa lo que contestaron entonces. De una Herramienta nueva no hay respuesta, y esos Expedientes se calculan sin ella.
- Una instalación que ya funcionaba sigue con el Catastro del producto hasta que añada la Herramienta en Reglas.
