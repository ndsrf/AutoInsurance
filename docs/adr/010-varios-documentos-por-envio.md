# ADR 010: Varios documentos por envío

## Estado

Aceptada. El tipo de cada documento lo propone ahora la IA ([ADR 012](012-clasificacion-con-ia.md)). El reparto sigue siendo del código.

## Contexto

Un bróker manda en un correo la solicitud, el cuestionario médico, la factura, las condiciones generales y su logotipo. La plataforma solo
admitía un PDF. Además, un correo puede traer solicitudes de dos clientes, y mezclar sus datos sería el peor error posible.

## Decisión

- Un **Envío** es lo que llega junto: los adjuntos de un correo, los ficheros de una llamada a la API o una carpeta en SFTP.
- El código dice de qué tipo es cada documento y de quién, sin IA (`backend/aip/documents/classify.py`). `backend/aip/rules/envelope.py` los
  agrupa por solicitud.
- Con una sola solicitud se abre un Expediente. La solicitud es el documento principal y los demás entran con las reglas de las Respuestas
  del bróker. Cada dato conserva el documento del que sale.
- Con dos solicitudes distintas no se abre nada. El Envío queda en Correos sin asignar con un reparto propuesto, y lo confirma quien puede ver
  cada documento.
- Dos solicitudes son la misma solo si coinciden en el tipo y en el cliente o la póliza, y nada de lo que las identifica es distinto.
- Un documento médico, un informe o uno sin reconocer obliga a que una persona lo mire: puede decir algo que ningún campo recoge.
- Una factura que coincide con el parte en número e importe no frena el pago: solo confirma. Si rellena o contradice algo, espera a una persona.
- Los documentos Sin datos se guardan cifrados y se ven en el Expediente, pero no se envían al modelo.
- Límites: 10 documentos, 100 páginas y 40 MB por Envío, además de los de cada fichero.
- Es la versión 9 de workflow. Los Expedientes abiertos siguen con la suya.

## Alternativas descartadas

- **Pegar todos los PDF en uno:** se perdería de qué documento sale cada dato, y la lectura de un Formato conocido.
- **Que un modelo reparta los documentos:** no se podría explicar ni repetir.
- **Separar dos solicitudes sin preguntar:** un cuestionario médico podría acabar en el Expediente de otra persona.
- **Aceptar lo que se pueda leer y avisar del resto:** nadie sabría si el fichero que falta era importante.

## Consecuencias

- Un fichero dañado o de un tipo no admitido rechaza el Envío entero. El aviso dice cuál es.
- Cada documento con datos es una lectura más. El límite acota el coste.
- Un Envío pendiente con dos clientes se cifra con la clave del primero. Hasta que se reparte o se descarta, borrar los datos del segundo no
  lo alcanza.
