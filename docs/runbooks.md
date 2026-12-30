# Qué hacer cuando algo va mal

Las alertas están en `/alerts` y en `./seguros alertas`. Cada aviso queda en la auditoría y, si se define
`ALERT_WEBHOOK_URL` en el servicio `archiver`, se envía también allí.

| Alerta | Mira | Haz |
| --- | --- | --- |
| Tasa de desacuerdo | `/qa`: en qué categoría se concentra | Pausa el agente, convierte las discrepancias en casos (`./seguros cosechar`) y crea un borrador. |
| Plazo vencido en una cola | `./seguros cola` | Reparte la cola. Si es por volumen, añade copias del worker que se esté quedando atrás. |
| Agente en pausa | Quién lo pausó, en `/governance` | Corrige la causa. Lo reactiva otra persona de Gobierno IA. |
| El proveedor falla | `./seguros traza <expediente>`: el error de cada llamada | El respaldo entra solo. Si fallan los dos, pausa el agente. |
| Un borrado de cliente dice que Langfuse no responde | Si está arrancado: `docker compose ps langfuse` | Ejecuta `make langfuse` y repite el borrado. No se ha destruido ninguna clave. |
| Cadena de auditoría rota | `./seguros auditoria`: la primera entrada que no cuadra | Trátalo como un incidente. Compara con los tramos `audit/` del bucket WORM, que no se pueden cambiar. |

## Copia de seguridad y recuperación

`make backup` para la plataforma, copia los cuatro volúmenes (PostgreSQL, MinIO, claves de firma y claves
de cifrado) a `data/backups/<fecha>` y vuelve a arrancar. La copia contiene las claves: guárdala como un secreto.

Para recuperar, deja la plataforma sin datos con `make reset` y ejecuta `make restore DIR=data/backups/<fecha>`.
La restauración comprueba las huellas y se niega a escribir sobre volúmenes que ya existen.

Es una copia en frío: hay parada, y se pierde lo ocurrido desde la última copia. Con datos reales harían falta
archivo continuo de PostgreSQL y réplica del almacenamiento.
