# Las reglas son de la Compañía, no del código

## Why

El software se puede vender a varias Compañías y cada una suscribe, tarifica y paga a su manera. Los criterios y la fórmula de la prima
estaban en el código, y solo las tasas se podían versionar.

## What Changes

- Un **Paquete de reglas** por Compañía, en ficheros YAML fuera del producto: criterios, fórmula, límites, Campos propios y casos, para
  Property, Life, Suplementos, siniestros, pagos y primas. En la demo están en `companias/`; pueden vivir en otro repositorio.
- La Compañía A decide y cobra lo mismo que antes. La Compañía B es otra, para demostrar que el producto no cambia.
- La pantalla **Reglas** sustituye a Producto: se cambian con formularios, se prueban, se evalúan y las aprueba otra persona.
- Versiones que no se editan, con fecha de entrada en vigor y vuelta atrás. Cada Expediente conserva la suya, y un sénior puede pasarlo a la
  nueva.
- La IA puede leer un manual y proponer reglas con su cita. Una persona elige.
- Se exportan y se importan. `./seguros reglas` sustituye a `./seguros producto`.

## Decisiones de diseño

Están en el [ADR 014](../../../../docs/adr/014-reglas-por-compania.md).

## Límites

- Una instalación es de una Compañía. No hay varias en la misma base de datos.
- No se conecta con el motor de reglas externo que ya tenga una Compañía.
- Los Suplementos no aparecen en los Expedientes que cambiarían.
- La Redacción de reglas no tiene Golden Dataset, así que una versión nueva de ese agente no se puede promocionar.
- Los estados esperados de `verificar`, `make demo` y `make e2e` son los de la Compañía A.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier ha pedido el conjunto, las versiones, los datos solo cuando hacen falta y la
pantalla. No ha confirmado:

1. Que siniestros, pagos y primas los apruebe Gobierno IA, porque ahí no hay un rol sénior.
2. Que una tarifa cambiada en el Registro de producto anterior no se traslade sola: se avisa al arrancar y se vuelve a poner en Reglas.

## Impact

Motor de reglas, workflows (versión 10), migración 0013, gateway, evaluación, portal, CLI, tests y documentación. Una persona autorizó
cambiar `backend/aip/evals/runner.py` y `scripts/test_gates.py`, sin bajar ningún umbral.
