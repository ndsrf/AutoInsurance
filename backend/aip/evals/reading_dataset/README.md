# Golden Dataset de lectura

Documentos y correos ficticios con los datos que hay que sacar de cada uno. `make eval` los recorre, y **Gobierno IA** los usa
para comparar un borrador con la versión activa.

Cada caso de `cases.json` lleva:

| Campo | Qué es |
| --- | --- |
| `file` | Un `.pdf`, o un `.txt` si es un correo sin adjunto: la primera línea es el asunto |
| `kind` | Tipo de solicitud que se debe reconocer |
| `layout` | Grupo con el que se compara el acierto: `Formato conocido`, `Formato cambiado`, `Logo y tabla`, `Carta`, `Escaneado` o `Correo sin PDF` |
| `format` | Formato que debe decir la Lectura: `STANDARD`, `CHANGED`, `OTHER`, `SCANNED` o `EMAIL` |
| `expected` | Todos los datos. `null` si el documento no lo dice: dar un valor ahí es inventarlo |

Para añadir uno, copia el fichero en esta carpeta con el siguiente número y escribe su entrada leyendo el documento, no
copiando lo que devuelve la IA. Usa solo datos ficticios: el repositorio es público.
