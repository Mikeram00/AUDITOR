# AUDITOR — Central de Auditorías

Herramienta interna de Control Interno (CeroCero / MUUK FITNESS) para auditar
existencias contra Odoo.

## Qué hace

Eliges el tipo de auditoría, escribes el SKU y Odoo te regresa, en ese momento:

- **A la mano**: las piezas que hay en el almacén.
- **En salida**: las piezas comprometidas en operaciones que todavía no se validan.
- **Libres**: a la mano menos las de salida.
- **Metraje**: en los SKU de piso, los metros totales de la variante.

Capturas lo que contó almacén, la diferencia se marca sola, y al final bajas el
Excel con el formato del machote: una hoja, "Auditoría del día". Cada auditoría
guardada se manda también al Google Sheets de auditorías y se guarda completa en Drive.

## Qué llega al Google Sheets y al Drive

Todo pasa por el recibidor de Apps Script (`RECIBIDOR SHEETS.gs.txt`, versión 6):

- **Pestaña AUDITORIAS**: un renglón por SKU. Columnas: Fecha, SKU, WH, TRANS, FLEX, MERMA
  (lo que Odoo tenía a la mano en cada almacén al contar; los almacenes que sí se contaron
  quedan sombreados en verde), Contado (suma de lo contado), Diferencia (Contado menos la suma
  de WH, TRANS, FLEX y MERMA), Quién contó, Incidencia, Auditoría (folio) y Foto (enlace a
  Drive, columna L). Si un SKU se contó en WH y en TRANS, va en un solo renglón.
- **Carpeta de Drive "AUDITOR - REGISTROS"**: un archivo JSON por auditoría, con todos sus renglones
  y los enlaces de las fotos. Es la memoria del registro. Lo borrado se mueve a la subcarpeta BORRADOS.
- **Pestaña REGISTRO**: el índice (un renglón por auditoría con su archivo de Drive). La pantalla
  "Registro de auditorías" se arma desde aquí, por eso sobrevive a los reinicios de Render.
- **Carpeta de Drive "AUDITOR - INCIDENCIAS"**: las fotos.

Las auditorías anteriores a la versión 6 que solo existen como renglones en AUDITORIAS también
aparecen en el registro (agrupadas por la columna Auditoría), sin detalle de almacén.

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
| `render.yaml`, `requirements.txt` | Lo que Render necesita para desplegar |
| `RECIBIDOR SHEETS.gs.txt` | El código del Apps Script del Sheets (no se sube: trae la clave) |

`diagnostico.json` lo escribe el programa cada vez que arranca, para revisar que
la conexión y los almacenes estén bien. No se sube.
