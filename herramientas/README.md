# Crear una herramienta

Una herramienta es una consulta a un sistema tuyo: la solvencia de una empresa, el historial de una matrícula, la zona de riesgo de una dirección. Las reglas de un ramo usan lo que contesta para decidir
o para calcular la prima.

La haces en el lenguaje que quieras y la ejecutas donde quieras. No se toca el código de la plataforma. Son dos piezas:

| Pieza | Qué es | Ejemplo |
| --- | --- | --- |
| Un servicio web | Recibe los datos y contesta | [`catastro/servicio.py`](catastro/servicio.py) |
| `herramienta.yaml` | Dice a la plataforma dónde está, qué se le envía y qué contesta | [`catastro/herramienta.yaml`](catastro/herramienta.yaml) |

## Con una IA

Abre este repositorio con tu asistente de programación, cambia lo que va entre corchetes y pégale esto:

```text
Lee herramientas/AGENTS.md y crea una herramienta nueva.

Qué consulta: [la solvencia de una empresa en nuestro sistema de riesgos]
Con qué datos de la solicitud: [el NIF del tomador]
Qué tiene que contestar: [una puntuación de 0 a 100 y si hay impagos, sí o no]
Cómo se accede a nuestro sistema: [documentación de su API, o «usa datos ficticios por ahora»]
Qué ramo la usa y para qué: [Property: por debajo de 30 puntos, que lo mire una persona]

No des por terminado nada hasta que «./seguros herramientas comprobar» salga con 0.
```

## Cómo entra en la plataforma

1. **Se comprueba.** `./seguros herramientas comprobar <carpeta>` llama al servicio con los ejemplos del fichero y dice qué hay que corregir.
2. **Se autoriza el servidor.** Quien administra la plataforma escribe su dirección y su contraseña en `herramientas.env` ([cómo](#la-contraseña)).
3. **Se añade a las reglas.** En **Reglas**, **Cambiar las reglas** y **Añadir una herramienta**, con el fichero. En la ficha del ramo se elige con qué campo se consulta. Desde la terminal,
   `./seguros herramientas anadir <carpeta> --ramo property --con nif`.
4. **Se usa.** Lo que contesta aparece como un dato más en los criterios, la prima y los casos de prueba.
5. **Se aprueba.** Al evaluar el borrador, la plataforma vuelve a llamar al servicio. Lo aprueban Gobierno IA y, si cambia un ramo, su sénior. Ninguno puede ser quien lo escribió.

Los expedientes que ya estaban abiertos siguen con las reglas con las que empezaron.

## La contraseña

Tu servicio no debería contestar a cualquiera. Por eso pide una contraseña, que la plataforma envía en cada llamada. No se escribe en `herramienta.yaml`, porque ese fichero lo ve quien consulta las reglas y se
descarga con ellas. Va en un fichero `herramientas.env` en la raíz del repositorio, que no se sube a GitHub:

```bash
# Servidores a los que se puede llamar, con su puerto si lo llevan. El de Catastro es el del ejemplo.
TOOL_HOSTS=catastro:8010,solvencia.miempresa.example
# TOOL_KEY_ y el id de la herramienta en mayúsculas
TOOL_KEY_SOLVENCIA=la-contraseña
```

Después, `make up`. La misma contraseña se configura en tu servicio. Para cambiarla, cámbiala en los dos sitios: no hace falta tocar las reglas.

## Qué puede hacer y qué no

- **Aporta datos y no decide.** Lo que se hace con ellos está en las reglas.
- **Solo recibe lo que declara su fichero.** Si es un NIF o una dirección, es un dato personal que sale de la plataforma: el borrado de un cliente no llega a tu servicio, así que no lo guardes ni lo registres.
- **Si no contesta, tarda o contesta algo que no encaja, el expediente lo ve una persona.** Nunca se aprueba solo.
- **No puede contestar con textos libres.** Solo números, importes, proporciones, sí o no y opciones de una lista.
- **Solo sirve para las consultas de un ramo.** El pago de siniestros, la emisión de pólizas y la Investigación de actividades siguen siendo código de la plataforma.
- **Puede sustituir a una consulta que ya trae la plataforma** si tiene el mismo id. Es lo que hace Catastro en la compañía A.
