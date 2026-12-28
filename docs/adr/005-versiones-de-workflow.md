# ADR 005: Versiones de workflow con `patched`

## Estado

Aceptada.

## Contexto

Temporal reconstruye el estado de un workflow repitiendo su historial con el código actual. Los Expedientes pueden
esperar días a una persona o a unos fondos, así que un cambio de código convive con ejecuciones abiertas. La demo
se actualiza con `docker compose up --build`, que sustituye el único contenedor de `worker-workflows`.

## Decisión

- Una versión entera por Expediente, fijada al arrancar y conservada hasta que se cierra.
- Una sola imagen de worker lleva todas las versiones admitidas. Al principio de la ejecución, antes de cualquier
  comando, se evalúa `workflow.patched("workflow-vN")`, la más nueva primero. Un historial sin marca es la
  versión 1.
- El código de workflow decide con `self.version`; no hay más llamadas a `patched`.
- `continue_as_new` lleva la versión en la entrada. Una ejecución continuada que no la trae viene del código
  anterior a las versiones y es la versión 1.
- La lista de versiones está en `backend/aip/workflow_versions.py`, fuera de `aip/workflows` porque el gateway
  también la lee y los servicios no importan workflows.
- Los historiales grabados en `backend/tests/histories/` se repiten en cada ejecución de los tests.

## Alternativas descartadas

- **Temporal Worker Versioning** (build ids fijados): exige mantener vivos los contenedores antiguos mientras se
  vacían sus Expedientes, y Compose reemplaza el único que hay.
- **Un `patched` en cada punto que cambia:** las combinaciones crecen con cada cambio y no se puede decir en qué
  versión está un Expediente.
- **Tipos de workflow nuevos (`...V2`):** duplica clases, y quien arranca un workflow tiene que saber cuál usar.
- **Esperar a que no quede ningún Expediente abierto:** puede tardar días y detiene la operación.

## Consecuencias

- Un cambio de comportamiento añade una versión y conserva la rama anterior hasta que se retira.
- Una versión se puede retirar cuando `./seguros versiones` dice que no le quedan Expedientes abiertos y Temporal
  UI no muestra ejecuciones suyas en curso.
- No se puede volver a una imagen anterior a una versión mientras queden Expedientes de esa versión abiertos.
