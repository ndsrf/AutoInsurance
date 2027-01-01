# Conectar un bróker u otro sistema

Una integración traduce entre un formato ajeno y el de la plataforma, el CDR. Sirve para recibir solicitudes en el formato de un bróker, para avisar a otro sistema de lo que ocurre, o para las dos cosas.

La haces en el lenguaje que quieras y la ejecutas donde quieras. No se toca el código de la plataforma. Son dos piezas:

| Pieza | Qué es | Ejemplo |
| --- | --- | --- |
| Un servicio web | Traduce | [`ejemplo_broker/servicio.py`](ejemplo_broker/servicio.py) |
| `integracion.yaml` | Dice a la plataforma dónde está, en qué dirección va y qué recibe | [`ejemplo_broker/integracion.yaml`](ejemplo_broker/integracion.yaml) |

Si solo quieres consultar un dato para decidir, lo que necesitas es una [herramienta](../herramientas/README.md). EIAC ya viene hecho: solo hay que [poner los códigos](#los-códigos-de-eiac).

## Con una IA

Abre este repositorio con tu asistente de programación, cambia lo que va entre corchetes y pégale esto:

```text
Lee integraciones/AGENTS.md y crea una integración nueva.

Con quién: [la correduría Atlas]
Dirección: [entrada: nos manda solicitudes / salida: le avisamos / las dos]
Su formato: [un ejemplo de lo que manda o espera, con datos ficticios]
Qué hay que avisarle: [pólizas emitidas y recibos]
Cómo se accede a su sistema: [documentación de su API, o «usa datos ficticios por ahora»]

No des por terminado nada hasta que «./seguros integraciones comprobar» salga con 0.
```

## Cómo entra en la plataforma

1. **Se comprueba.** `./seguros integraciones comprobar <carpeta>` llama al servicio con los ejemplos del fichero, sin clave y simulando un fallo, y dice qué hay que corregir.
2. **Se autoriza el servidor.** Quien administra la plataforma escribe su dirección y su contraseña en `integraciones.env`, que no se sube a GitHub:

   ```bash
   # Servidores a los que se puede llamar, con su puerto si lo llevan. El primero es el del ejemplo.
   INTEGRATION_HOSTS=ejemplo-broker:8020,api.atlas.example
   # INTEGRATION_KEY_ y el id de la integración en mayúsculas
   INTEGRATION_KEY_ATLAS=la-contraseña
   ```

   Después, `make up`.
3. **Se añade a las reglas.** En **Reglas**, **Cambiar las reglas** y **Añadir una integración**, con el fichero. Desde la terminal, `./seguros integraciones anadir <carpeta>`.
4. **Se aprueba.** Al evaluar el borrador, la plataforma vuelve a llamar al servicio. Lo aprueba Gobierno IA, y no puede ser quien lo escribió.
5. **Se vigila.** En **Integraciones**, la pestaña **Conectores HTTP** enseña los últimos envíos y por qué falló el que falló.

## Los códigos de EIAC

Están en el fichero `integraciones.yaml` de cada compañía, junto a las integraciones: la clave de la aseguradora, los mediadores y el ramo de la DGSFP de cada ramo. Un ejemplo:
[`companias/compania-a/integraciones.yaml`](../companias/compania-a/integraciones.yaml). Sus códigos son ficticios.

Un bróker que trabaja solo por correo no necesita EIAC ni código. Apúntalo en `sin_eiac` y no se le hacen lotes:

```yaml
eiac:
  sin_eiac: [BRK-OTRO]
```

Uno que no está ni en `mediadores` ni en `sin_eiac` tiene sus lotes rechazados, con el aviso de que falta su código.

## Qué puede hacer y qué no

- **Traduce y no decide.** Una solicitud traducida pasa por las mismas reglas que las demás.
- **Lo que no cumple el CDR no entra.** La plataforma lo comprueba entero y dice qué campo falla.
- **Un envío puede repetirse,** con la misma clave. El servicio tiene que reconocerlo.
- **Recibe datos personales.** El borrado de un cliente no llega a tu servicio, así que no los registres y guarda solo lo imprescindible. No se le envían datos de salud, cuentas bancarias ni sospechas de fraude.
