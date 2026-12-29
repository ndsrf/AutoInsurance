# Afinar la lectura de cada campo

## Why

De cada campo la IA solo recibe su nombre, su etiqueta y su tipo. Todo lo demás está en un prompt común, así que afinar «Facturación anual» en Ciber
cambia la lectura de todos los ramos que comparten ese prompt, y lo tiene que hacer Gobierno IA en lugar de quien conoce el dato.

## What Changes

1. Cada campo de un Ramo, y su importe asegurado, admite cuatro **Indicaciones de lectura**: cómo leerlo, con qué otros nombres aparece, con qué no
   confundirlo y un ejemplo. Son parte de las reglas de la Compañía.
2. Las reciben los dos pasos de la lectura, Ingesta e Interpretación, solo en ese Ramo. Un campo sin indicaciones se lee igual que hasta ahora.
3. Si cambian, la evaluación del borrador lee los Golden Datasets de lectura y de decisión con ellas y sin ellas. Leer peor en un solo formato, o dar un valor
   que no está, bloquea la aprobación.
4. No se aprueba lo que no se ha podido probar: un campo que ningún caso trae, o una explicación que el lector simulado no lee.
5. **Probar lectura** en el editor de Reglas y `./seguros reglas leer`: qué se saca de un PDF con lo escrito, de qué frase, y qué se leía antes. No guarda nada.
6. Capturas de esta pantalla y de la de los prompts en Gobierno IA, que faltaba.

## Decisiones de diseño

En el [ADR 017](../../../../docs/adr/017-indicaciones-de-lectura.md).

## Fuera de alcance

- Indicaciones en los datos que fija el producto: tomador, NIF, fecha de efecto y los campos de siniestros, Suplementos y primas.
- Escribir casos de lectura desde el portal para un Ramo o un campo nuevo.
- Que la IA proponga las indicaciones a partir de las correcciones de Lecturas.

## Supuestos sin confirmar

Javier aceptó los cuatro datos por campo, el botón y que haya que pasar por el Golden Dataset. No ha confirmado:

1. Que un campo sin ningún caso no se pueda aprobar con indicaciones.
2. Que «también aparece como» sí se pueda aprobar con el lector simulado, porque ese lector sí busca esos nombres.
3. Que cambiar la versión de la Ingesta o de la Interpretación obligue a evaluar otra vez el borrador de reglas.

## Impact

Reglas, lectura, portal, CLI, tests y documentación. Sin migración ni versión de workflow. El formato del paquete no cambia y la huella de las reglas sin
indicaciones es la misma.
