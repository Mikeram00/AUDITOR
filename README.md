# AUDITOR — Central de Auditorías

Herramienta interna de Control Interno (CeroCero / MUUK FITNESS) para auditar
existencias contra Odoo.

## Menú principal y secciones (10/12/2026)

La dirección raíz `/` ahora abre un menú con dos tarjetas (`inicio.html`):

- **Auditorías** (`/auditorias`): el AUDITOR de siempre; sigue eligiendo celular o computadora según el aparato (`/movil` y `/pc` siguen funcionando).
- **Recepciones** (`/recepciones`, `recepciones.html`): sección nueva para capturar las llegadas de proveedor. Por ahora es solo la pantalla base; la primera versión será la plantilla de pisos, con dos bases (Google Sheets y registros propios) que se comparan entre sí. Odoo solo lectura.

**Recepciones, pestañas Pendientes y Supervisadas** (`recepciones.html`, `/api/recepciones`):

- **Pendientes**: recepciones de órdenes de compra en estado "Lista" en Odoo (solo lectura, en vivo). Cada una muestra pedido, recibido, falta, recepciones hechas, última recepción y total de la OC. Se marcan en rojo con alertas calculadas (precio $0.00, orden de 7 días o más sin recibir nada, 30 días o más sin recepciones) y las notas manuales de `recepciones_notas.json` (con enlaces a Slack). Filtros: todas, con alertas, sin recibir, parciales.
- **Supervisadas**: las que Miguel revisó y están correctas. El botón "Marcar como supervisada" pide merma, incidencias y una nota para el TOP, guarda una foto de la recepción en `REGISTROS/RECEPCIONES/supervisadas.json` y la saca de Pendientes; "Devolver a pendientes" la regresa. `recepciones_semilla.json` trae las ya revisadas de arranque (WH/IN/01234, Sutsa, P00835).
- Pendiente: segunda base en Google Sheets y comparación entre las dos (se pide permiso antes de escribir en el Sheets). En Render los registros propios se pierden al reiniciar mientras no haya disco persistente o el Sheets.

Las dos pantallas del AUDITOR traen un botón "Menú" para volver (casita en el celular, "‹ Menú" en la computadora).

## Qué hace

Eliges el tipo de auditoría, escribes el SKU y Odoo te regresa, en ese momento:

- **A la mano**: las piezas que hay en el almacén.
- **En salida**: las piezas comprometidas en operaciones que todavía no se validan.
- **Libres**: a la mano menos las de salida.
- **Metraje**: en los SKU de piso, los metros totales de la variante.

Capturas lo que contó almacén, la diferencia se marca sola, y al final bajas el
Excel con el formato del machote: una hoja, "Auditoría del día". Cada auditoría
guardada se manda también al Google Sheets de auditorías y se guarda completa en Drive.

## Pisos en metros (primer paso, 3/12/2026)

En Odoo cada color de piso es una familia de variantes por corte (VIN-JAZCHO140-1M, -3M, -5M, -10M...),
todas en piezas. En el almacén el piso no se cuenta por pieza sino en metros: rollos completos y piezas
cortadas de cualquier metraje. Por eso el AUDITOR trata el color como un solo SKU en metros:

- Al escribir la familia (`VIN-JAZCHO140`) o elegirla en las sugerencias ("Piso en metros · Jazz 1.40M
  (Chocolate)"), el servidor (`consultar_piso`, puerta `/api/piso?familia=`) suma en metros todas las
  variantes del color en cada almacén (disponible para uso × metros por pieza) y manda también el
  detalle variante por variante. `/api/sku` con una familia contesta lo mismo; con una variante agrega
  `familiaPiso` para ofrecer el conteo en metros.
- En el celular la tarjeta de piso muestra la tabla de Odoo del almacén que se está contando, variante por
  variante (8 pz × 1 m = 8 m ... total 194 m; FBA y ML Full no entran) y tres apartados de captura:
  "Rollos completos" (cuántos × metros de cada rollo; se propone la variante más larga), "Cortadas" (todas
  las variantes del color con contador: sale una pieza de 5M, se toca + en 5M) y "Otro metraje" (piezas
  que no son de ninguna variante, cuántas × metros). La suma en metros es lo contado y se compara contra
  los metros de Odoo de ese almacén; la diferencia sale en metros. El detalle de cada almacén se guarda con
  la tarjeta (`detalle[almacén]` = rollos, cortes, piezas) y sobrevive al respaldo del teléfono.
- Al guardar, el renglón del piso lleva `unidad: "m"`, `color`, existencias y contado en metros, y el detalle
  en sus propios campos: `rollos` ("3 × 30 m"), `cortadas` ("2 de 5M, 1 de 3M") y `otros` ("1 × 2.5 m").
  En el registro `metros_contados` va aparte de `piezas_contadas`.
- **Pestaña PISOS del Sheets** (recibidor v6.7, decisión de Miguel 3/12/2026): los pisos no van a la pestaña
  de piezas sino a PISOS, una fila por color y todo en metros: Fecha, SKU, Color, WH, TRANS, FLEX, MERMA,
  Contado, Diferencia, Rollos, Cortadas, Quién contó, Incidencia, Auditoría y Foto. El recibidor la crea
  sola si no existe (título en la fila 1, encabezados en la fila 2) y las columnas se buscan por nombre, así
  que se puede reacomodar. Con varios almacenes contados, Rollos y Cortadas llevan el almacén adelante
  ("WH: 3 × 30 m · TRANS: 20 de 2M"); las piezas de otro metraje van en Cortadas como "Otros 1 × 2.5 m".
  Los almacenes contados se pintan de verde como en la de piezas. Borrar una auditoría mueve sus filas a
  BORRADAS PISOS; `marcar_contados` y `corregir_existencias` también actúan sobre PISOS. El programa manda
  `filas_pisos`, `marcas_pisos`, `enlaces_pisos` y `fotos_pisos` en la misma acción `pegar`; si el
  recibidor publicado es anterior a la v6.7, avisa que hay que pegarla.
- Solo entran los VIN con terminación en metros (Jazz, Espiga, Tex, Lex, Dan, Afe...). Los PISOPVC (losetas),
  resistol, polines y demás siguen por pieza. Si se reabre una auditoría con pisos desde el Registro, lo
  contado regresa como una sola pieza con esos metros para corregirla.
- En la central, la pantalla Registro muestra los pisos en un apartado "Pisos" aparte, con las mismas
  columnas que la pestaña PISOS (Color, metros por almacén, Contado, Diferencia, Rollos, Cortadas). La
  responsiva en PDF pone la unidad "m" en Odoo, Contado y Diferencia de los pisos, lleva Rollos y
  Cortadas en la incidencia y separa "Metros de piso sobrantes / faltantes" de las piezas.
- Pendiente para los siguientes pasos: la tarjeta de piso en la vista de computadora y qué hacer con
  las variantes.

## Qué llega al Google Sheets y al Drive

Todo pasa por el recibidor de Apps Script (`RECIBIDOR SHEETS.gs.txt`, versión 6.5):

- **Pestaña AUDITORIAS**: un renglón por SKU. Columnas: Fecha, SKU, WH, TRANS, FLEX, MERMA
  (lo que Odoo tenía disponible para uso en cada almacén al contar, es decir a la mano menos lo
  reservado, cambio del 2/12/2026; los almacenes que sí se contaron
  quedan sombreados en verde), Contado (suma de lo contado), Diferencia (Contado menos la suma
  de WH, TRANS, FLEX y MERMA), Quién contó, Incidencia, Auditoría (folio) y Foto (enlace a
  Drive). Si un SKU se contó en WH y en TRANS, va en un solo renglón.
  Acomodo limpio de Miguel (3/12/2026): la fila 1 es el título "AUDITORIAS", los encabezados van en
  la fila 2 y "Quién contó" y "Auditoría" se escriben una sola vez por auditoría, en celdas combinadas
  que abarcan todos sus SKU. El recibidor busca solo el renglón de encabezados (el que trae SKU y
  Auditoría), combina esas dos columnas al pegar, alarga el filtro de la hoja a los renglones nuevos y,
  al leer, rellena las celdas combinadas hacia abajo para saber de qué auditoría es cada renglón.
  Si la pestaña no se llama AUDITORIAS, usa la primera que traiga ese encabezado (nunca INDICE,
  BORRADAS, PISOS ni BORRADAS PISOS). Al abrir la dirección `/exec` en el navegador dice qué pestaña usa
  y en qué fila están los encabezados.
  El sombreado verde de WH, TRANS, FLEX o MERMA es lo que le dice al Registro qué almacén se contó.
  Si una auditoría se acomodó a mano y quedó sin color, la acción `marcar_contados` del recibidor
  (v6.6; puerta `/api/marcar_contados` del programa con el folio y los almacenes) la pinta; y al
  leer, cualquier relleno en esas celdas cuenta como contado, no solo el verde exacto.
- **Carpeta de Drive "AUDITOR - REGISTROS"**: un archivo JSON por auditoría, con todos sus renglones
  y los enlaces de las fotos. Es la memoria del registro. Lo borrado se mueve a la subcarpeta BORRADOS.
- **Pestaña INDICE (oculta)**: el índice (un renglón por auditoría con su archivo de Drive). La pantalla
  "Registro de auditorías" se arma desde aquí, por eso sobrevive a los reinicios de Render. Hasta el
  2/12/2026 se llamaba REGISTRO; si esa pestaña sigue siendo el índice el recibidor la renombra y la
  oculta, y si no existe ninguna la crea y la vuelve a llenar con los JSON de Drive (guardados y
  borrados). Se ve con Ver > Hojas ocultas; no hace falta tocarla.
- **Carpeta de Drive "AUDITOR - INCIDENCIAS"**: las fotos.

Las auditorías anteriores a la versión 6 que solo existen como renglones en AUDITORIAS también
aparecen en el registro (agrupadas por la columna Auditoría), sin detalle de almacén.

La pantalla **Registro de auditorías** de la central (2/12/2026) usa el mismo acomodo que la pestaña
AUDITORIAS: la lista muestra Auditoría, Fecha, Quién contó, SKU, Difieren, Incidencias y Sheets; al
abrir una auditoría se ve un renglón por SKU con WH, TRANS, FLEX, MERMA (lo de Odoo al contar; el
almacén contado va sombreado en verde con lo de Odoo arriba en negro y lo contado abajo en verde),
Contado, Diferencia, Quién contó, Incidencia y Foto. El programa arma ese resumen al abrir la auditoría
(`renglones_por_sku`). Las auditorías que solo existen en la hoja las reconstruye el recibidor (v6.1)
con las existencias por almacén y el sombreado tal como quedaron en la hoja, así se ve lo que Odoo
tenía al contar y no lo de hoy; solo si no trae existencias se piden a Odoo en ese momento, solo lectura.

## Permiso de Drive para el recibidor (una sola vez)

Si al guardar una auditoría el programa reporta "No cuentas con el permiso para llamar a DriveApp", el
Apps Script tiene el código nuevo pero Google no le ha concedido el permiso de Drive. Pegar renglones en
la hoja sí funciona; guardar el archivo de la auditoría, las fotos y la responsiva no. Solución: en el
editor de Apps Script elegir la función `autorizar` en la lista de funciones, dar Ejecutar y aceptar los
permisos (Revisar permisos, la cuenta, Configuración avanzada, Ir a ..., Permitir). Pasó el 2/12/2026:
las auditorías P1 y P2 de ese día quedaron solo en la hoja, sin nombre ni firma del auditado.

## Auditoría cerrada y reabrir con contraseña

Al tocar **Guardar en el registro** en el celular, la auditoría queda cerrada: se esconde la captura y los
botones de contar, incidencia y borrar se apagan, y abajo aparece la barra "Auditoría cerrada" con el folio.
Así nadie le mueve a un conteo que ya está en el registro y en el Sheets. El botón **Reabrir** pide la
contraseña de Control Interno; la revisa el servidor en `/api/reabrir` (variable `AUDITOR_CLAVE_REABRIR` en
Render; si no está, usa la misma de borrar, `AUDITOR_CLAVE_BORRAR`). Reabierta, se puede volver a contar y al
guardarla otra vez se crea un folio nuevo (P2, P3...); la anterior se borra desde la central si ya no sirve.
Reiniciar (piezas en cero o vaciar la lista) arranca una auditoría nueva y quita el candado. El estado
cerrado se guarda con el respaldo del teléfono, así que sobrevive a cerrar la app.

## Aviso de duplicado

Al tocar **Guardar en el registro**, el celular manda sus SKU a `/api/duplicado` y el servidor revisa las
auditorías de hoy (Drive y hoja). Si alguna ya trae esos SKU, aparece la ventana "Ya hay una auditoría de
hoy" con el folio, la hora, quién contó, el auditado y cuántos SKU coinciden, y dos salidas:
**Es corrección: reemplaza la anterior** (pide la contraseña de reabrir; la nueva se guarda y la anterior
se borra: archivo a BORRADOS en Drive, índice marcado y sus renglones de AUDITORIAS a la pestaña BORRADAS)
o **Es nueva: guardar aparte**. Sin conexión con el servidor se guarda como siempre. Desde el recibidor
v6.4, borrar una auditoría desde la central también mueve sus renglones de la hoja a BORRADAS.

## Registro de auditorías en el celular

El botón de lista en la cabecera del celular abre el Registro: las auditorías guardadas (folio, fecha, quién
contó, SKU, difieren, incidencias, Sheets) y, al tocar una, el detalle por SKU con el mismo acomodo que la
central (almacén sombreado con lo de Odoo arriba y lo contado abajo). Es solo lectura. El botón **Reabrir en
este teléfono** pide la contraseña de Control Interno y carga esa auditoría al conteo: una tarjeta por SKU con
lo contado en cada almacén, las existencias se vuelven a pedir a Odoo (las de hoy) y las notas de incidencia
se conservan; las fotos no se traen. Si el teléfono tenía un conteo sin guardar, pregunta antes de
reemplazarlo. Lo que se corrija se guarda como un folio nuevo. Las auditorías que solo existen en la hoja
se cargan con lo que hay ahí.

## Responsiva de ajustes en PDF

En el Registro de auditorías, al abrir una auditoría, el botón **Responsiva PDF** arma el documento
formal de los ajustes: folio `RESP-CI-AAAAMMDD-P#`, datos de la auditoría, la tabla de SKU
que difieren con los mismos números que el Registro y la hoja AUDITORIAS (un renglón por SKU: en qué
almacenes se contó, Odoo = suma de lo disponible en WH, TRANS, FLEX y MERMA al contar, Contado total,
Diferencia = Contado menos esa suma, e incidencia con enlace a la foto), la cláusula **Condiciones de la auditoría** (la auditoría queda sujeta a cualquier
ajuste posterior con el consentimiento de ambas partes, Control Interno y Almacén; el texto vive en
`CLAUSULA_AJUSTES` en `AUDITOR.py`) y los dos bloques de firma: Control Interno y Almacén.
La casilla "todos los renglones" incluye también los que cuadraron. El texto de enterado que firma el
auditado en el celular repite la misma condición en una línea.

El PDF se abre en otra pestaña para verlo o imprimirlo y, al mismo tiempo, se guarda en la carpeta
de Drive **AUDITOR - RESPONSIVAS**; el enlace queda en el registro y en la columna Responsiva de la
pestaña oculta INDICE. Si se vuelve a generar, reemplaza al anterior con el mismo folio.

Lo genera el servidor con la librería `reportlab` (está en `requirements.txt`; en la computadora
se instala con `pip install reportlab pillow`). Odoo sigue en solo lectura: la responsiva no modifica nada.

### Auditado y firma de enterado desde el teléfono

Al tocar **Guardar en el registro** en el celular, la app pregunta el **nombre del auditado** (la persona
de Almacén que acompañó el conteo) y pasa a la pantalla de firma: muestra el texto de enterado y un
recuadro para firmar con el dedo. Al tocar **Firmar y guardar** se guarda la auditoría con el nombre,
la firma y el texto aceptado, y el servidor genera de inmediato la responsiva con las dos firmas y la
sube a Drive; la app muestra el folio y un enlace al PDF. También se puede **Guardar sin auditado**,
y entonces la responsiva sale con el bloque de Almacén en blanco para firmar a mano.

Texto de enterado: "Firmo la presente auditoría y me doy por enterado(a) de los conteos realizados en
mi presencia y de las diferencias detectadas contra Odoo. Acepto que de ellas se deriven los ajustes o
revisiones que correspondan, los cuales serán aplicados por Almacén en Odoo y verificados por Control
Interno." (Está en `movil.html`, constante `TEXTO_ENTERADO`.)

### Firma automática de Control Interno

El bloque "Elaboró — Control Interno" sale ya firmado: imagen de la firma, nombre y la fecha y hora
en que se generó el PDF. El de Almacén queda en blanco para firmar a mano.

- **Nombre**: variable `AUDITOR_FIRMANTE` (si no existe, "Miguel Ángel Ramírez García").
- **Imagen**: un PNG de la firma, de preferencia con fondo transparente y apaisado (unos 600 x 200 px).
  - En la computadora: guardarlo como `firma_control_interno.png` junto al programa. Está en `.gitignore`,
    nunca se sube a GitHub.
  - En Render: variable `AUDITOR_FIRMA_B64` con el PNG en base64. Para obtenerlo, en PowerShell:
    `[Convert]::ToBase64String([IO.File]::ReadAllBytes("firma_control_interno.png")) | Set-Clipboard`
    y pegar el portapapeles en el valor de la variable (Render, servicio auditor, Environment).
- Si no hay imagen, el bloque sale con el nombre y la fecha, y la línea de firma en blanco.

### Publicar una versión nueva del recibidor

1. Abre el Sheets de auditorías, Extensiones > Apps Script.
2. Pega todo el contenido de `RECIBIDOR SHEETS.gs.txt` encima del código que había y guarda.
3. Implementar > Administrar implementaciones > lápiz de la implementación activa > Versión: **Nueva versión** > Implementar.
   Así la dirección `/exec` no cambia y no hay que tocar `SHEETS_URL` en Render ni en `sheets_config.py`.
4. Si abres la dirección `/exec` en el navegador debe decir `"version":"v6"`.

**Solo lectura.** El programa únicamente consulta Odoo. No crea, no modifica y
no valida nada.

## Cómo se elige el almacén

- **En el celular**: cada SKU muestra un recuadro por almacén (WH, TRANS, AMSF y ME) con su disponible. Tocas el que estás contando y ahí queda el conteo. Si tocas otro almacén en la misma tarjeta, lo que llevabas se queda guardado en el anterior (el recuadro muestra "12 pz") y cuentas el nuevo; puedes regresar al anterior y sigue donde lo dejaste. Al guardar o bajar el Excel sale un renglón por cada almacén contado.
- **En la computadora**: dos modos. **Masiva** toma de golpe WH, TRANS y AMSF; **Fast** cuenta un almacén a la vez.

## Lista preparada y respaldo en el teléfono

- **Cargar lista** (vista de celular): trae los SKU que Control Interno dejó preparados en
  `lista_auditoria.json` (junto al programa), en el orden de la lista y con su nota (piezas en
  la remisión, kit, etc.). Las tarjetas entran sin almacén; se toca el almacén al contar.
  La lista se genera desde `Claude-Miguel\Auditoria TikTok duplicada\existencias_wh_solo_lectura.py --lista`
  y hay que subirla al repo para que llegue a Render.
- **Respaldo automático**: cada cambio del conteo se guarda en el propio teléfono y se recupera
  solo al volver a abrir la app. Se borra al vaciar la lista desde Reiniciar.
- **Borrar** (botón en cada tarjeta): quita el conteo de ese SKU. Siempre pregunta antes y muestra
  lo que llevas contado; puedes borrar solo el almacén que estás contando o quitar la tarjeta completa.

## Dos formas de correrlo

### 1. En la computadora (oficina)

1. Doble clic en `ABRIR AUDITOR.bat`.
2. Se abre una ventana negra y el navegador con la central.
3. Deja la ventana negra abierta mientras auditas. Para terminar, ciérrala.

Desde el celular en el mismo WiFi: la ventana negra escribe la dirección que hay
que teclear en el teléfono.

### 2. En la nube (Render), para usarlo desde cualquier lugar

El mismo programa corre en [Render](https://render.com) y queda en una dirección
`https://...onrender.com` que se abre desde cualquier teléfono con internet.

Primera vez:

1. Entra a render.com con tu cuenta de GitHub.
2. **New > Blueprint**, elige el repo `AUDITOR`. Render lee `render.yaml`.
3. Render pide los valores de estas variables (no van en el código):

   | Variable | Qué es |
   |---|---|
   | `ODOO_URL` | Dirección de Odoo, por ejemplo `https://empresa.odoo.com` |
   | `ODOO_DB` | Nombre de la base de datos de Odoo |
   | `ODOO_USER` | Usuario de Odoo (de solo lectura) |
   | `ODOO_API_KEY` | Llave de API de ese usuario |
   | `SHEETS_URL` | Dirección del recibidor del Sheets (termina en `/exec`) |
   | `SHEETS_CLAVE` | La clave escrita en el código del Sheets |
   | `AUDITOR_CODIGO` | Código para entrar desde el teléfono. Que sea largo. |
   | `AUDITOR_CLAVE_BORRAR` | Contraseña para borrar una auditoría |

4. **Apply**. En unos minutos Render da la dirección del servicio.

Cada vez que subes cambios al repo, Render vuelve a desplegar solo.

Cosas que hay que saber del plan gratuito:

- El servicio se duerme a los 15 minutos sin uso. La primera vez que lo abres
  después de un rato tarda hasta un minuto en despertar.
- El disco del servidor se borra cuando Render reinicia o despliega. Por eso el registro
  vive en Drive (carpeta AUDITOR - REGISTROS y pestaña REGISTRO del Sheets); la carpeta
  REGISTROS del servidor es solo una copia de trabajo que se vuelve a llenar sola.

## Instalarlo en el teléfono como aplicación

Abre la dirección de Render en el teléfono, escribe el código de acceso y luego:

- **iPhone (Safari)**: botón Compartir, "Añadir a pantalla de inicio".
- **Android (Chrome)**: menú de tres puntos, "Instalar aplicación" o
  "Añadir a pantalla de inicio".

Queda un icono AUDITOR con el logo de CeroCero y abre a pantalla completa, sin
barra del navegador. El código se pide una sola vez por teléfono.

## Credenciales

En la computadora, el programa lee la llave de Odoo de `..\API ODOO\odoo_config_ecommerce.py`,
fuera de esta carpeta y fuera de este repositorio. En Render la lee de las
variables de entorno.

**Ninguna llave se sube a GitHub.** Si una se sube una vez, queda en el
historial y hay que cambiarla en Odoo.

## Archivos

| Archivo | Para qué es |
|---|---|
| `ABRIR AUDITOR.bat` | Lo que abres con doble clic en la computadora |
| `AUDITOR.py` | El programa que habla con Odoo y levanta la central |
| `index.html` | La central, vista de computadora |
| `movil.html` | La central, vista de celular |
| `manifest.webmanifest`, `sw.js`, `iconos/` | Lo que permite instalarla como app en el teléfono |
| `render.yaml`, `requirements.txt` | Lo que Render necesita para desplegar (`requirements.txt` trae `reportlab` para la responsiva) |
| `RECIBIDOR SHEETS.gs.txt` | El código del Apps Script del Sheets (no se sube: trae la clave) |

`diagnostico.json` lo escribe el programa cada vez que arranca, para revisar que
la conexión y los almacenes estén bien. No se sube.
