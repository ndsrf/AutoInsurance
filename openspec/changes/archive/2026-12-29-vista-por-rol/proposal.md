# Cada persona ve solo lo suyo, y un superusuario que lo ve todo

## Why

El menú enseñaba todas las pantallas a todo el mundo y el rol de Gobierno IA podía abrir cualquier Expediente. Alex, que
supervisa los agentes, veía las pólizas de los clientes sin necesitarlas. Faltaba, en cambio, alguien que pudiera ver la
plataforma entera.

## What Changes

- Al elegir usuario, el menú, las pantallas y el simulador se limitan a lo que ve su rol. Si la pantalla abierta no es suya, se
  pasa a la primera de su menú.
- Gobierno IA deja de ver Expedientes, pólizas, Lecturas, pagos y el contenido descifrado, también por la API y en Temporal UI.
- Usuario nuevo, `super.lectura`: lo ve todo y no puede aprobar, corregir, configurar ni borrar.

| Pantalla | Suscripción | Sénior | Siniestros | Finanzas | Gobierno IA | Superusuario |
| --- | --- | --- | --- | --- | --- | --- |
| Underwriter Workbench | Sí | Sí | | | | Sí |
| Claims y Finanzas | | | Sí | Sí | | Sí |
| Pólizas, Lecturas | Sí | Sí | Sí | Sí | | Sí |
| Gobierno IA | | | | | Sí | Sí |
| Inspección aleatoria | Sí | Sí | | | Sin Expedientes | Sí |
| Producto | | Sí | | | Sí | Sí |
| Alertas | Sí | Sí | Sí | Sí | Sí | Sí |

## Decisiones de diseño

- **Una sola tabla,** `backend/aip/security/access.py`. De ella salen el menú y los permisos de la API. Un test falla si
  aparece una pantalla sin fila.
- **El superusuario se resuelve en `require`:** pasa en cualquier consulta y en ninguna escritura. Una operación nueva queda
  cerrada para él sin que nadie se acuerde de excluirlo.
- **Al cambiar de usuario se descarta lo que había en pantalla,** aunque la consulta sea la misma.

## Límites

- Gobierno IA conserva el nombre de los clientes en «Privacidad», porque sin él no puede atender un borrado, la auditoría y la
  traza ya redactada de cada llamada al modelo.
- El simulador hace de bróker, firmante y banco. Quien lo maneja, superusuario incluido, puede crear Expedientes.
- El PAS y el banco simulados siguen con sus consultas abiertas en su propio puerto.

## Supuestos sin confirmar

No se ha hecho la entrevista de `grill-with-docs`. Javier no ha confirmado:

1. Que el superusuario sea de solo lectura.
2. Que Gobierno IA conserve Producto, en consulta, y los indicadores de Inspección aleatoria.
3. Que Siniestros y Finanzas sigan compartiendo pantalla.

## Impact

Gateway, Auth, Codec Server, portal, CLI, tests y documentación. Sin migración ni versión de workflow: el usuario nuevo se
crea con `make up`.
