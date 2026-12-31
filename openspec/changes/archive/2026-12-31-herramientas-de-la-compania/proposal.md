# Herramientas que añade la Compañía

## Why

Un Ramo solo podía consultar las cinco fuentes que trae el producto. Javier preguntó si los clientes podrían crear las suyas con una IA, añadirlas y configurarlas, y pidió hacerlo con instrucciones para sus developers.

## What Changes

- Una Compañía puede añadir una Herramienta: un servicio web suyo y un fichero que dice dónde está, qué se le envía y qué contesta.
- Se comprueba con un comando, se añade desde Reglas o desde la terminal y se elige en la ficha de un Ramo, como las demás Consultas.
- Al evaluar un borrador se prueba de verdad cada Herramienta nueva o cambiada.
- La aprueba Gobierno IA y, si un Ramo la usa, también su sénior.
- Catastro pasa a ser la primera, en la Compañía A, y sirve de plantilla. `herramientas/README.md` lo explica a una persona y `herramientas/AGENTS.md`, a su IA.

## Límites

- Solo para las Consultas de un Ramo. La Investigación, los pagos y la emisión siguen siendo código.
- Contesta números, importes, proporciones, sí o no y opciones. No admite textos libres.
- Se ha probado con el servicio de ejemplo, no con uno real de un tercero.

## Supuestos sin confirmar

1. Gobierno IA aprueba las Herramientas. Hasta ahora no aprobaba reglas.
2. Un fallo del servicio lo ve siempre una persona, aunque «no consta» se pueda ignorar.

## Impact

Reglas de la Compañía, Ramos, evaluación de reglas, portal, CLI, `docker-compose.yml` y documentación. Sin migración ni versión nueva de workflow.

`backend/aip/evals/runner.py` cambia, con la autorización de Javier, para decidir sin las Herramientas nuevas en los Golden Datasets. No cambian los casos ni los umbrales.
