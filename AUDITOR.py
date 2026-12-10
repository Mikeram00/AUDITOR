# -*- coding: utf-8 -*-
"""
AUDITOR — Central de Auditorías de Control Interno (CeroCero)

QUÉ HACE
--------
Abre la central de auditorías en tu navegador y, cada vez que escribes un SKU,
le pregunta a Odoo cuántas piezas hay a la mano y cuántas están en salida.

SOLO LECTURA: este programa únicamente consulta. No crea, no modifica y no
valida nada en Odoo.

CÓMO SE USA
-----------
Doble clic en "ABRIR AUDITOR.bat". Se abre una ventana negra (déjala abierta
mientras auditas) y el navegador con la central. Para terminar, cierra la
ventana negra.

DESDE EL CELULAR
----------------
La ventana negra te escribe la dirección que hay que teclear en el teléfono.
El celular tiene que estar en el mismo WiFi que esta computadora. La página
se acomoda sola: en computadora abre la central, en teléfono abre la vista
de conteo con botones grandes.

DE DÓNDE SACA LA LLAVE
----------------------
En tu computadora: del archivo odoo_config_ecommerce.py que vive en una carpeta
hermana de esta, por ejemplo API o API ODOO. El programa la busca solo, así que
puedes mover la carpeta de lugar sin romper nada. No hay copia de la llave aquí.

En la nube (Render): de las variables de entorno ODOO_URL, ODOO_DB, ODOO_USER y
ODOO_API_KEY. Si esas variables existen, el archivo ya no hace falta.

EN LA NUBE
----------
El mismo programa corre en Render sin cambios. Ahí toma el puerto de la variable
PORT, no abre navegador, y el código de acceso y la clave para borrar salen de
AUDITOR_CODIGO y AUDITOR_CLAVE_BORRAR. El Sheets sale de SHEETS_URL y SHEETS_CLAVE.
"""

import os, re, sys, json, base64, hashlib, webbrowser, importlib.util, xmlrpc.client, threading, urllib.request
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ---------------------------------------------------------------------------
# CÓDIGO DE ACCESO para entrar desde el celular.
# Cámbialo por el que quieras. Déjalo vacío ("") para quitarlo.
# Desde esta misma computadora nunca te lo va a pedir.
# En la nube se toma de la variable AUDITOR_CODIGO (ahí conviene uno largo:
# es lo único que separa internet de tu stock).
CODIGO_DE_ACCESO = os.environ.get("AUDITOR_CODIGO", "2026")

# Contraseña que se pide para borrar una auditoría del registro.
# En la nube se toma de la variable AUDITOR_CLAVE_BORRAR.
CLAVE_PARA_BORRAR = os.environ.get("AUDITOR_CLAVE_BORRAR", "cer0cer0")
# Contraseña para reabrir en el celular una auditoria ya guardada (Miguel, 2/12/2026).
# Si no se define AUDITOR_CLAVE_REABRIR en Render, se usa la misma que para borrar.
CLAVE_PARA_REABRIR = os.environ.get("AUDITOR_CLAVE_REABRIR") or CLAVE_PARA_BORRAR
# ---------------------------------------------------------------------------

# True cuando corre en Render (Render define la variable RENDER). También se
# puede forzar con AUDITOR_NUBE=1 en cualquier otro servidor.
EN_NUBE = bool(os.environ.get("RENDER") or os.environ.get("AUDITOR_NUBE"))

BASE = os.path.dirname(os.path.abspath(__file__))
NOMBRE_CFG = "odoo_config_ecommerce.py"
VARS_ODOO = ("ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")


def config_en_entorno():
    """True si las cuatro variables de Odoo vienen en el entorno (caso Render)."""
    return all(os.environ.get(v) for v in VARS_ODOO)


def buscar_config():
    """Encuentra las credenciales de Odoo aunque muevas la carpeta o le cambies el nombre."""
    padre = os.path.dirname(BASE)
    for ruta in (os.path.join(padre, "API", NOMBRE_CFG),
                 os.path.join(padre, "API ODOO", NOMBRE_CFG),
                 os.path.join(BASE, NOMBRE_CFG)):
        if os.path.exists(ruta):
            return ruta
    try:
        for nombre in sorted(os.listdir(padre)):
            ruta = os.path.join(padre, nombre, NOMBRE_CFG)
            if os.path.exists(ruta):
                return ruta
    except Exception:
        pass
    return os.path.join(padre, "API", NOMBRE_CFG)


CFG = buscar_config()
REGISTROS = os.path.join(BASE, "REGISTROS")
FOTOS = os.path.join(REGISTROS, "FOTOS")
CFG_SHEETS = os.path.join(BASE, "sheets_config.py")
PUERTO = int(os.environ.get("PORT") or 8777)

# Lo que se guarda en la cookie del teléfono: una huella del código, no el código.
HUELLA_CODIGO = hashlib.sha256(("auditor|" + CODIGO_DE_ACCESO).encode("utf-8")).hexdigest()[:32]

# Almacenes que usa la central (código en Odoo -> nombre que ve Miguel)
ALMACENES = {
    "WH":    "Almacén General",
    "TRANS": "En tránsito",
    "AMSF":  "Amazon Seller Flex",
    "ME":    "Merma",
}

ESTADOS = {
    "draft": "Borrador", "waiting": "Esperando", "confirmed": "Esperando",
    "partially_available": "Parcial", "assigned": "Lista",
}

ODOO = {"ok": False}
MOVIL = re.compile(r"iphone|android|ipad|ipod|mobile|silk", re.IGNORECASE)
CACHE_UBIC = {}


# ---------------------------------------------------------------- conexión
def cargar_config():
    if config_en_entorno():
        return tuple(os.environ[v].strip() for v in VARS_ODOO)
    spec = importlib.util.spec_from_file_location("odoo_config", CFG)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.ODOO_URL, m.ODOO_DB, m.ODOO_USER, m.ODOO_API_KEY


def conectar():
    url, db, user, key = cargar_config()
    common = xmlrpc.client.ServerProxy(url + "/xmlrpc/2/common", allow_none=True)
    version = common.version().get("server_version")
    uid = common.authenticate(db, user, key, {})
    if not uid:
        raise RuntimeError("Odoo no aceptó el usuario o la llave.")
    models = xmlrpc.client.ServerProxy(url + "/xmlrpc/2/object", allow_none=True)
    ODOO.update(ok=True, url=url, db=db, uid=uid, key=key, models=models, version=version)


def leer(modelo, metodo, *args, **kw):
    """Única puerta a Odoo. Solo métodos de lectura."""
    if metodo not in ("search_read", "search", "search_count", "read"):
        raise RuntimeError("Este programa solo puede leer de Odoo.")
    return ODOO["models"].execute_kw(ODOO["db"], ODOO["uid"], ODOO["key"],
                                     modelo, metodo, list(args), kw)


# ---------------------------------------------------------------- almacenes
def almacenes_odoo():
    whs = leer("stock.warehouse", "search_read",
               [["code", "in", list(ALMACENES.keys())]],
               fields=["id", "name", "code", "lot_stock_id"])
    out = {}
    for w in whs:
        out[w["code"]] = {"id": w["id"], "nombre_odoo": w["name"],
                          "raiz": w["lot_stock_id"][0] if w.get("lot_stock_id") else None}
    return out


def ubicaciones_de(raiz):
    """Ids de la ubicación raíz del almacén y de todo lo que cuelga de ella."""
    if raiz in CACHE_UBIC:
        return CACHE_UBIC[raiz]
    ids = leer("stock.location", "search", [["id", "child_of", raiz]])
    CACHE_UBIC[raiz] = set(ids)
    return CACHE_UBIC[raiz]


# ---------------------------------------------------------------- metraje
def metros_por_pieza(prod):
    """1) atributo de la variante en Odoo   2) terminación del SKU"""
    ids = prod.get("product_template_attribute_value_ids") or []
    if ids:
        try:
            vals = leer("product.template.attribute.value", "read", ids,
                        fields=["name", "attribute_id"])
            for v in vals:
                attr = (v.get("attribute_id") or ["", ""])[1].lower()
                nombre = str(v.get("name") or "")
                if "metr" in attr or "metr" in nombre.lower():
                    n = re.search(r"(\d+(?:[.,]\d+)?)", nombre)
                    if n:
                        return float(n.group(1).replace(",", ".")), "atributo de Odoo"
        except Exception:
            pass
    cod = str(prod.get("default_code") or "")
    n = re.search(r"-(\d+(?:[.,]\d+)?)M$", cod, re.IGNORECASE)
    if n:
        return float(n.group(1).replace(",", ".")), "terminación del SKU"
    return 0, "sin metraje"


# ---------------------------------------------------------------- pisos en metros
# Un color de piso (Miguel, 3/12/2026) es una familia de variantes por corte: VIN-JAZCHO140-1M, -3M,
# -5M, -10M... En Odoo cada variante tiene piezas, pero en el almacen el piso no se cuenta por pieza
# sino en metros: rollos completos y piezas cortadas de cualquier metraje. Por eso la familia se
# consulta como un solo SKU (VIN-JAZCHO140): la existencia de cada almacen es la suma en metros de
# todas sus variantes (piezas x metros por pieza), y lo contado se compara en metros.
# Solo entran los VIN con terminacion en metros; los PISOPVC (losetas), resistol, etc. siguen por pieza.
FAMILIA_PISO = re.compile(r"^(VIN-[A-Z0-9-]+?)-(\d+(?:[.,]\d+)?)M$", re.I)


def familia_de(sku):
    """(familia, metros) si el SKU es una variante de piso por metros; None si no lo es."""
    m = FAMILIA_PISO.match((sku or "").strip().upper())
    return (m.group(1), float(m.group(2).replace(",", "."))) if m else None


def nombre_familia(display_name, metros):
    """'Jazz 1.40M (Chocolate, 3M)' -> 'Jazz 1.40M (Chocolate)': el nombre del color sin el corte."""
    nombre = re.sub(r"^\[[^\]]*\]\s*", "", display_name or "")
    etiqueta = re.escape(("%g" % metros) + "M")
    nombre = re.sub(r",\s*" + etiqueta + r"\s*\)", ")", nombre, flags=re.I)
    nombre = re.sub(r"\(\s*" + etiqueta + r"\s*,\s*", "(", nombre, flags=re.I)
    nombre = re.sub(r"\s*\(\s*" + etiqueta + r"\s*\)", "", nombre, flags=re.I)
    return re.sub(r"\s{2,}", " ", nombre).strip()      # Odoo trae dobles espacios ("Jazz  (Chocolate)")


def variantes_piso(familia):
    """Las variantes de Odoo de un color de piso (VIN-JAZCHO140-1M, -3M, ...). Solo lectura."""
    familia = (familia or "").strip().upper()
    if not familia:
        return []
    prods = leer("product.product", "search_read", [["default_code", "=ilike", familia + "-%M"]],
                 fields=["id", "display_name", "default_code", "product_tmpl_id",
                         "product_template_attribute_value_ids"], limit=60)
    fuera = []
    for p in prods:
        f = familia_de(p.get("default_code"))
        if f and f[0] == familia:
            fuera.append(p)
    return fuera


def consultar_piso(familia):
    """Un color de piso como un solo SKU en metros: por almacen la suma en metros de todas sus
    variantes (disponible para uso), mas el detalle variante por variante para la pantalla."""
    if not ODOO.get("ok"):
        return {"ok": False, "error": "Ahorita no hay conexión con Odoo."}
    familia = (familia or "").strip().upper()
    prods = variantes_piso(familia)
    if not prods:
        return {"ok": False, "error": "Odoo no tiene variantes de piso (-1M, -3M, ...) para " + familia + "."}
    whs = almacenes_odoo()
    totales = {nom: {"aMano": 0.0, "reservado": 0.0, "disponible": 0.0, "piezas": 0.0, "salidas": []}
               for nom in ALMACENES.values()}
    variantes, nombre = [], ""
    for p in sorted(prods, key=lambda x: familia_de(x["default_code"])[1]):
        metros, _ = metros_por_pieza(p)
        if not metros:
            metros = familia_de(p["default_code"])[1]
        if not nombre:
            nombre = nombre_familia(p.get("display_name"), metros)
        alm = {}
        for cod, nom in ALMACENES.items():
            w = whs.get(cod)
            if not w or not w["raiz"]:
                alm[nom] = {"aMano": 0, "disponible": 0}
                continue
            a_mano, res = existencias_en(p["id"], w["raiz"])
            alm[nom] = {"aMano": round(a_mano, 2), "disponible": round(a_mano - res, 2)}
            t = totales[nom]
            t["aMano"] += a_mano * metros
            t["reservado"] += res * metros
            t["disponible"] += (a_mano - res) * metros
            t["piezas"] += a_mano
        variantes.append({"sku": p["default_code"], "metros": metros, "almacenes": alm})
    for t in totales.values():
        for k in ("aMano", "reservado", "disponible", "piezas"):
            t[k] = round(t[k], 2)
    return {"ok": True, "piso": True, "sku": familia, "familia": familia, "nombre": nombre,
            "unidad": "m", "metros": 0, "origenMetros": "familia de piso", "kit": "",
            "variantes": variantes, "almacenes": totales,
            "hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


# ---------------------------------------------------------------- buscador
def buscar_sku(texto):
    """Sugerencias mientras se escribe. Solo lectura."""
    q = (texto or "").strip()
    if not ODOO.get("ok") or len(q) < 2:
        return []
    dominio = ["|", ["default_code", "ilike", q], ["name", "ilike", q]]
    try:
        prods = leer("product.product", "search_read", dominio,
                     fields=["default_code", "display_name"], limit=60)   # 60: las variantes de piso se juntan por color
    except Exception:
        return []
    fuera = []
    for p in prods:
        cod = p.get("default_code") or ""
        if not cod:
            continue
        nombre = re.sub(r"^\[[^\]]*\]\s*", "", p.get("display_name") or "")
        fuera.append({"sku": cod, "nombre": nombre})
    alto = q.upper()
    fuera.sort(key=lambda x: (0 if x["sku"].upper().startswith(alto) else 1, x["sku"]))
    # Colores de piso (Miguel, 3/12/2026): en las sugerencias va solo la familia (VIN-TEXNEG140), que se
    # cuenta en metros; las variantes por corte (-1M, -3M...) no se muestran. Que hacer con las variantes
    # queda para un paso siguiente.
    familias, resto = {}, []
    for x in fuera:
        f = familia_de(x["sku"])
        if not f:
            resto.append(x)
        elif f[0] not in familias:
            familias[f[0]] = nombre_familia(x["nombre"], f[1])
    pisos = [{"sku": fam, "nombre": "Piso en metros · " + nom, "piso": True} for fam, nom in familias.items()]
    pisos.sort(key=lambda x: (0 if x["sku"].startswith(alto) else 1, x["sku"]))
    return (pisos + resto)[:12]


# ---------------------------------------------------------------- kits
# Un kit (KIT2, par, set) tiene su propio SKU en Odoo pero no tiene piezas propias:
# su existencia sale de las piezas que lo componen (lista de materiales tipo "phantom").
# Regla de Odoo: existencia del kit = MENOR de (existencia de la pieza / piezas por kit), hacia abajo.
def receta_kit(prod, prof=0):
    """{sku_pieza: {"id", "nombre", "porKit"}} si el producto es kit; {} si no lo es."""
    boms = leer("mrp.bom", "search_read",
                [["type", "=", "phantom"], "|", ["product_id", "=", prod["id"]],
                 "&", ["product_id", "=", False],
                 ["product_tmpl_id", "=", (prod.get("product_tmpl_id") or [0])[0]]],
                fields=["product_qty", "bom_line_ids"], limit=1)
    if not boms or not boms[0].get("bom_line_ids"):
        return {}
    b = boms[0]
    lineas = leer("mrp.bom.line", "search_read", [["id", "in", b["bom_line_ids"]]],
                  fields=["product_id", "product_qty"])
    comp = {}
    for l in lineas:
        pid, etiqueta = l["product_id"][0], l["product_id"][1]
        m = re.match(r"\s*\[([^\]]+)\]", str(etiqueta or ""))
        csku = (m.group(1).strip() if m else str(etiqueta or "").strip()).upper()
        nombre = re.sub(r"^\s*\[[^\]]+\]\s*", "", str(etiqueta or "")).strip()
        por_kit = (l.get("product_qty") or 0) / (b.get("product_qty") or 1)
        if csku in comp:
            comp[csku]["porKit"] += por_kit
        else:
            comp[csku] = {"id": pid, "nombre": nombre, "porKit": por_kit}
    return comp


def existencias_en(pid, raiz):
    """A la mano y reservado de un producto dentro de un almacen (ubicacion raiz y sus hijas)."""
    quants = leer("stock.quant", "search_read",
                  [["product_id", "=", pid], ["location_id", "child_of", raiz]],
                  fields=["quantity", "reserved_quantity"])
    a_mano = sum(q.get("quantity") or 0 for q in quants)
    reservado = sum(q.get("reserved_quantity") or 0 for q in quants)
    return a_mano, reservado


def existencias_kit(comp, raiz):
    """Existencia del kit en un almacen, calculada desde sus piezas (regla de Odoo)."""
    a_mano, disp, piezas = [], [], []
    for csku, c in comp.items():
        am, res = existencias_en(c["id"], raiz)
        n = c["porKit"] or 1
        a_mano.append(int(am // n))
        disp.append(int(max(0, am - res) // n))
        piezas.append({"sku": csku, "nombre": c["nombre"], "porKit": round(n, 2),
                       "aMano": round(am, 2), "disponible": round(am - res, 2)})
    k_mano = min(a_mano) if a_mano else 0
    k_disp = min(disp) if disp else 0
    return {"aMano": k_mano, "reservado": k_mano - k_disp, "disponible": k_disp,
            "salidas": [], "piezas": piezas}


# ---------------------------------------------------------------- consulta
def consultar_sku(sku):
    if not ODOO.get("ok"):
        return {"ok": False, "error": "Ahorita no hay conexión con Odoo. "
                                      "Cierra esta ventana, revisa tu internet y vuelve a abrir el programa."}
    sku = (sku or "").strip().upper()
    if not sku:
        return {"ok": False, "error": "Escribe un SKU."}

    campos = ["id", "display_name", "default_code", "product_tmpl_id",
              "product_template_attribute_value_ids"]
    prods = leer("product.product", "search_read", [["default_code", "=", sku]],
                 fields=campos, limit=2)
    if not prods:
        prods = leer("product.product", "search_read", [["default_code", "ilike", sku]],
                     fields=campos, limit=2)
    if not prods:
        return {"ok": False, "error": "Odoo no tiene ningún producto con la referencia " + sku + "."}
    # Un color de piso (VIN-JAZCHO140) no es un producto de Odoo: son sus variantes por metros.
    # Si lo que se pidio es la familia, se consulta como piso en metros (3/12/2026).
    if all((familia_de(p.get("default_code")) or ("",))[0] == sku for p in prods) \
            and not any((p.get("default_code") or "").strip().upper() == sku for p in prods):
        return consultar_piso(sku)
    if len(prods) > 1:
        return {"ok": False, "error": "Hay más de un producto que empieza con " + sku +
                                      ". Escribe la referencia completa."}

    prod = prods[0]
    pid = prod["id"]
    nombre = re.sub(r"^\[[^\]]*\]\s*", "", prod.get("display_name") or "")
    metros, origen_metros = metros_por_pieza(prod)
    familia_piso = (familia_de(prod.get("default_code")) or ("",))[0]

    # Si es kit, la existencia se calcula desde sus piezas en cada almacen.
    try:
        comp = receta_kit(prod)
    except Exception:
        comp = {}
    kit = ""
    if comp:
        kit = "Kit: " + " + ".join(c["nombre"] + " (" + s + ") x" + ("%g" % c["porKit"])
                                  for s, c in comp.items())

    whs = almacenes_odoo()
    salida = {}
    for cod, nom in ALMACENES.items():
        w = whs.get(cod)
        if not w or not w["raiz"]:
            salida[nom] = {"aMano": 0, "reservado": 0, "disponible": 0, "salidas": []}
            continue

        if comp:
            salida[nom] = existencias_kit(comp, w["raiz"])
            continue

        locs = ubicaciones_de(w["raiz"])

        quants = leer("stock.quant", "search_read",
                      [["product_id", "=", pid], ["location_id", "child_of", w["raiz"]]],
                      fields=["quantity", "reserved_quantity", "location_id"])
        a_mano = sum(q.get("quantity") or 0 for q in quants)
        reservado = sum(q.get("reserved_quantity") or 0 for q in quants)
        disponible = a_mano - reservado

        movs = leer("stock.move", "search_read",
                    [["product_id", "=", pid],
                     ["state", "not in", ["done", "cancel"]],
                     ["location_id", "child_of", w["raiz"]]],
                    fields=["product_uom_qty", "state", "date", "picking_id",
                            "location_dest_id", "partner_id", "reference"])

        salidas = []
        for mv in movs:
            dest = mv.get("location_dest_id") or [0, ""]
            if dest[0] in locs:
                continue  # se queda dentro del mismo almacén: no es salida
            pick = mv.get("picking_id") or [0, mv.get("reference") or "Sin folio"]
            socio = mv.get("partner_id")
            salidas.append({
                "folio": pick[1],
                "fecha": str(mv.get("date") or "")[:10],
                "canal": (socio[1] if socio else dest[1]),
                "piezas": round(mv.get("product_uom_qty") or 0, 2),
                "estado": ESTADOS.get(mv.get("state"), mv.get("state")),
            })
        salidas.sort(key=lambda s: s["fecha"])
        salida[nom] = {"aMano": round(a_mano, 2),
                       "reservado": round(reservado, 2),
                       "disponible": round(disponible, 2),
                       "salidas": salidas}

    return {"ok": True, "sku": prod.get("default_code") or sku, "nombre": nombre,
            "metros": metros, "origenMetros": origen_metros,
            "kit": kit, "familiaPiso": familia_piso,
            "almacenes": salida,
            "hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


# ---------------------------------------------------------------- Google Sheets
def config_sheets():
    """Lee la direccion del Sheets. Primero del entorno (nube), luego del archivo.
    Si no hay ninguna de las dos, se trabaja sin Sheets."""
    if os.environ.get("SHEETS_URL"):
        return os.environ["SHEETS_URL"].strip(), (os.environ.get("SHEETS_CLAVE") or "").strip()
    if not os.path.exists(CFG_SHEETS):
        return None, None
    try:
        spec = importlib.util.spec_from_file_location("sheets_config", CFG_SHEETS)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return getattr(m, "SHEETS_URL", None), getattr(m, "SHEETS_CLAVE", "")
    except Exception:
        return None, None


def hablar_con_sheets(cuerpo, timeout=40):
    """Manda un JSON al recibidor del Sheets (Apps Script) y regresa su respuesta como dict.
    Es la unica puerta al Sheets y al Drive; la clave se agrega aqui."""
    url, clave = config_sheets()
    if not url:
        return {"ok": False, "error": "Sin sheets_config.py: no hay Sheets conectado."}
    cuerpo = dict(cuerpo)
    cuerpo["clave"] = clave
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    try:
        pet = urllib.request.Request(url, data=datos,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(pet, timeout=timeout) as resp:
            texto = resp.read().decode("utf-8", "replace")
    except Exception as e:
        return {"ok": False, "error": "No pude hablar con el Sheets: " + str(e)[:140]}
    try:
        return json.loads(texto)
    except Exception:
        return {"ok": False, "error": "El Sheets contestó algo raro: " + texto[:120]}


# Codigo del almacen (WH, TRANS, AMSF, ME) a partir del nombre que trae el renglon.
CODIGO_DE_ALMACEN = {v: k for k, v in ALMACENES.items()}
CODIGO_DE_ALMACEN.update({k: k for k in ALMACENES})
# Acomodo de la pestaña AUDITORIAS (Miguel, 1/12/2026 por la tarde), un renglon por SKU:
# A Fecha, B SKU, C WH, D TRANS, E FLEX, F MERMA, G Contado, H Diferencia,
# I Quien conto, J Incidencia, K Auditoria, L Foto (la pega el recibidor).
# Desde el 3/12/2026 la hoja trae un titulo en la fila 1 y los encabezados en la fila 2, y
# "Quien conto" y "Auditoria" van combinados para todos los SKU de la auditoria. De eso se
# encarga el recibidor (v6.5): aqui se siguen mandando los 11 valores en cada renglon.
# C a F = lo que Odoo tenia DISPONIBLE PARA USO en cada almacen al contar (a la mano menos lo
#         reservado; Miguel, 2/12/2026), los contados se sombrean.
# Contado = suma de lo contado en los almacenes contados.
# Diferencia = Contado - (WH + TRANS + FLEX + MERMA), como lo definio Miguel en la hoja.
COLUMNAS_ALMACEN = {"WH": 3, "TRANS": 4, "AMSF": 5, "ME": 6}
ORDEN_ALMACENES = ("WH", "TRANS", "AMSF", "ME")


def codigo_almacen(nombre):
    n = (nombre or "").strip()
    return CODIGO_DE_ALMACEN.get(n) or CODIGO_DE_ALMACEN.get(n.upper()) or n.upper()


def entero_si_se_puede(v):
    """Odoo regresa 609.0; en la hoja se ve mejor 609."""
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except Exception:
        return v


def disponible_de(r):
    """Lo disponible para uso del renglon (a la mano menos reservado); si no viene, lo a la mano."""
    d = r.get("disponible")
    return d if d is not None else (r.get("aMano") or 0)


def completar_existencias(renglones):
    """Deja en cada renglon 'existencias' = {WH: disponible para uso, TRANS: ..., AMSF: ..., ME: ...}.
    El celular ya lo manda; si no viene (vista de computadora o pagina vieja) se pregunta a
    Odoo una vez por SKU. Solo lectura."""
    por_sku = {}
    for r in renglones:
        ex = r.get("existencias")
        if isinstance(ex, dict) and ex:
            por_sku.setdefault((r.get("sku") or "").strip().upper(), dict(ex))
    for r in renglones:
        sku = (r.get("sku") or "").strip().upper()
        if not sku:
            continue
        if sku not in por_sku:
            ex = {}
            if ODOO.get("ok"):
                try:
                    c = consultar_sku(sku)
                    if c.get("ok"):
                        for nom, w in (c.get("almacenes") or {}).items():
                            disp = w.get("disponible")
                            ex[codigo_almacen(nom)] = entero_si_se_puede((disp if disp is not None else w.get("aMano")) or 0)
                except Exception:
                    ex = {}
            por_sku[sku] = ex
        ex = dict(por_sku[sku])
        if r.get("almacen"):          # lo del almacen contado es lo mas fresco
            ex[codigo_almacen(r.get("almacen"))] = disponible_de(r)
        r["existencias"] = ex
    return renglones


def filas_para_sheets(registro):
    """Un renglon por SKU con el acomodo de la pestaña AUDITORIAS.
    Devuelve (filas, marcas, foto_por_fila, enlaces):
      marcas        = celdas de los almacenes contados, para sombrearlas en la hoja
      foto_por_fila = {fila de la hoja: indice del renglon que trae la foto por subir}
      enlaces       = fotos que ya estaban en Drive (cuando se vuelve a subir una auditoria)"""
    fecha = registro.get("fecha_corta") or registro.get("fecha") or ""
    folio = registro.get("nombre") or registro.get("id") or ""
    quien_reg = registro.get("quien") or ""
    grupos, orden = {}, []
    for i, r in enumerate(registro.get("renglones") or []):
        if es_piso(r):                # los pisos en metros van a la pestaña PISOS (filas_pisos_para_sheets)
            continue
        sku = (r.get("sku") or "").strip().upper()
        if sku not in grupos:
            grupos[sku] = []
            orden.append(sku)
        grupos[sku].append((i, r))
    filas, marcas, foto_por_fila, enlaces = [], [], {}, []
    for sku in orden:
        rs = grupos[sku]
        ex = {}
        for _, r in rs:
            if isinstance(r.get("existencias"), dict):
                ex.update(r["existencias"])
        contados = {}
        for _, r in rs:
            if r.get("almacen"):
                cod = codigo_almacen(r.get("almacen"))
                ex[cod] = disponible_de(r)
                contados[cod] = contados.get(cod, 0) + (r.get("contado") or 0)
        if contados:
            total_odoo = sum(ex.get(c) or 0 for c in ORDEN_ALMACENES)
            contado = entero_si_se_puede(sum(contados.values()))
            diferencia = entero_si_se_puede(contado - total_odoo)
        else:
            contado = diferencia = ""
        notas = [r.get("nota") for _, r in rs if r.get("nota")]
        con_foto = any(r.get("fotoArchivo") or r.get("fotoUrl") for _, r in rs)
        incidencia = " · ".join(notas) or ("Con foto" if con_foto else "")
        quien = next((r.get("quien") for _, r in rs if r.get("quien")), None) or quien_reg
        filas.append([
            fecha, sku,
            entero_si_se_puede(ex.get("WH", "")), entero_si_se_puede(ex.get("TRANS", "")),
            entero_si_se_puede(ex.get("AMSF", "")), entero_si_se_puede(ex.get("ME", "")),
            contado, diferencia, quien, incidencia, folio,
        ])
        n = len(filas) - 1
        cols = [COLUMNAS_ALMACEN[c] for c in contados if c in COLUMNAS_ALMACEN]
        if cols:
            marcas.append({"fila": n, "columnas": cols})
        for i, r in rs:
            if r.get("fotoArchivo"):
                foto_por_fila[n] = i
                break
            if r.get("fotoUrl"):
                enlaces.append({"fila": n, "url": r.get("fotoUrl")})
                break
    return filas, marcas, foto_por_fila, enlaces


# ---------------------------------------------------------------- pisos en metros al Sheets
# Pestaña PISOS (Miguel, 3/12/2026): una fila por color, todo en metros, con el detalle en columnas:
# Fecha, SKU, Color, WH, TRANS, FLEX, MERMA, Contado, Diferencia, Rollos, Cortadas, Quién contó,
# Incidencia, Auditoría (y Foto, que agrega el recibidor). Los pisos no van a la pestaña de piezas.
COLUMNAS_ALMACEN_PISOS = {"WH": 4, "TRANS": 5, "AMSF": 6, "ME": 7}


def es_piso(r):
    return bool(r.get("piso")) or r.get("unidad") == "m"


def metros_si_se_puede(v):
    """Metros con dos decimales; si es entero, sin decimales."""
    try:
        f = round(float(v), 2)
    except Exception:
        return v
    return int(f) if f == int(f) else f


def filas_pisos_para_sheets(registro):
    """Igual que filas_para_sheets pero solo con los pisos en metros, para la pestaña PISOS.
    Devuelve (filas, marcas, foto_por_fila, enlaces)."""
    fecha = registro.get("fecha_corta") or registro.get("fecha") or ""
    folio = registro.get("nombre") or registro.get("id") or ""
    quien_reg = registro.get("quien") or ""
    grupos, orden = {}, []
    for i, r in enumerate(registro.get("renglones") or []):
        if not es_piso(r):
            continue
        sku = (r.get("sku") or "").strip().upper()
        if sku not in grupos:
            grupos[sku] = []
            orden.append(sku)
        grupos[sku].append((i, r))
    filas, marcas, foto_por_fila, enlaces = [], [], {}, []
    for sku in orden:
        rs = grupos[sku]
        ex = {}
        for _, r in rs:
            if isinstance(r.get("existencias"), dict):
                ex.update(r["existencias"])
        contados, rollos, cortadas = {}, [], []
        for _, r in rs:
            if r.get("almacen"):
                cod = codigo_almacen(r.get("almacen"))
                ex[cod] = disponible_de(r)
                contados[cod] = contados.get(cod, 0) + (r.get("contado") or 0)
                # Con varios almacenes, cada detalle lleva su almacen adelante.
                pref = (cod + ": ") if len(rs) > 1 else ""
                if r.get("rollos"):
                    rollos.append(pref + r["rollos"])
                piezas = [r.get("cortadas") or "", ("Otros " + r["otros"]) if r.get("otros") else ""]
                piezas = [p for p in piezas if p]
                if piezas:
                    cortadas.append(pref + " · ".join(piezas))
        if contados:
            total_odoo = sum(ex.get(c) or 0 for c in ORDEN_ALMACENES)
            contado = metros_si_se_puede(sum(contados.values()))
            diferencia = metros_si_se_puede(sum(contados.values()) - total_odoo)
        else:
            contado = diferencia = ""
        notas = [r.get("nota") for _, r in rs if r.get("nota")]
        con_foto = any(r.get("fotoArchivo") or r.get("fotoUrl") for _, r in rs)
        incidencia = " · ".join(notas) or ("Con foto" if con_foto else "")
        quien = next((r.get("quien") for _, r in rs if r.get("quien")), None) or quien_reg
        color = next((r.get("color") or r.get("nombre") for _, r in rs if r.get("color") or r.get("nombre")), "")
        filas.append([
            fecha, sku, color,
            metros_si_se_puede(ex.get("WH", "")), metros_si_se_puede(ex.get("TRANS", "")),
            metros_si_se_puede(ex.get("AMSF", "")), metros_si_se_puede(ex.get("ME", "")),
            contado, diferencia, " · ".join(rollos), " · ".join(cortadas), quien, incidencia, folio,
        ])
        n = len(filas) - 1
        cols = [COLUMNAS_ALMACEN_PISOS[c] for c in contados if c in COLUMNAS_ALMACEN_PISOS]
        if cols:
            marcas.append({"fila": n, "columnas": cols})
        for i, r in rs:
            if r.get("fotoArchivo"):
                foto_por_fila[n] = i
                break
            if r.get("fotoUrl"):
                enlaces.append({"fila": n, "url": r.get("fotoUrl")})
                break
    return filas, marcas, foto_por_fila, enlaces


def renglones_por_sku(registro):
    """El mismo acomodo que la pestaña AUDITORIAS, pero para la pantalla del Registro en la central
    (Miguel, 2/12/2026): un renglon por SKU con WH, TRANS, FLEX y MERMA de Odoo, cuales se contaron,
    Contado, Diferencia, quien conto, incidencia y fotos. No se guarda; se arma al abrir la auditoria."""
    filas, marcas, _, _ = filas_para_sheets(registro)
    columna_a_codigo = {v: k for k, v in COLUMNAS_ALMACEN.items()}
    contados_por_fila = {m["fila"]: [columna_a_codigo[c] for c in m["columnas"]] for m in marcas}
    fotos_por_sku = {}
    # Lo contado en cada almacen (para mostrarlo abajo de lo de Odoo, Miguel 2/12/2026) y los almacenes
    # que la hoja trae sombreados cuando la auditoria se reconstruye desde el Sheets.
    contado_por_sku = {}
    sombreados_por_sku = {}
    for r in registro.get("renglones") or []:
        sku = (r.get("sku") or "").strip().upper()
        url = r.get("fotoUrl") or ("/" + r["fotoArchivo"] if r.get("fotoArchivo") else "")
        if url:
            fotos_por_sku.setdefault(sku, []).append(url)
        if r.get("almacen"):
            cod = codigo_almacen(r.get("almacen"))
            d = contado_por_sku.setdefault(sku, {})
            d[cod] = entero_si_se_puede(d.get(cod, 0) + (r.get("contado") or 0))
        for cod in r.get("contados") or []:
            if cod not in sombreados_por_sku.setdefault(sku, []):
                sombreados_por_sku[sku].append(cod)
    # Auditorias viejas reconstruidas desde la hoja: traen contado y "a la mano" pero no el almacen.
    sin_almacen = {}
    for r in registro.get("renglones") or []:
        if not r.get("almacen") and r.get("sku"):
            s = sin_almacen.setdefault((r.get("sku") or "").strip().upper(), {"contado": 0, "aMano": 0})
            s["contado"] += r.get("contado") or 0
            s["aMano"] += r.get("aMano") or 0
    salida = []
    for n, f in enumerate(filas):
        sku = f[1]
        contado, diferencia = f[6], f[7]
        if contado == "" and sku in sin_almacen:
            contado = entero_si_se_puede(sin_almacen[sku]["contado"])
            diferencia = entero_si_se_puede(contado - sin_almacen[sku]["aMano"])
        contados = list(contados_por_fila.get(n, []))
        for cod in sombreados_por_sku.get(sku, []):
            if cod not in contados:
                contados.append(cod)
        por_almacen = dict(contado_por_sku.get(sku, {}))
        # Varios almacenes sombreados en la hoja y un solo total: el conteo se muestra abajo del primero.
        if not por_almacen and contados and contado != "":
            por_almacen[contados[0]] = contado
        salida.append({
            "sku": sku,
            "WH": f[2], "TRANS": f[3], "AMSF": f[4], "ME": f[5],
            "contados": contados,
            "contado_por_almacen": por_almacen,
            "contado": contado, "diferencia": diferencia,
            "quien": f[8], "incidencia": f[9],
            "fotos": fotos_por_sku.get(sku, []),
        })
    # Pisos en metros, al final, con su unidad y el detalle de rollos y cortadas.
    filas_p, marcas_p, _, _ = filas_pisos_para_sheets(registro)
    columna_a_codigo_p = {v: k for k, v in COLUMNAS_ALMACEN_PISOS.items()}
    for n, f in enumerate(filas_p):
        sku = f[1]
        contados = [columna_a_codigo_p[c] for m in marcas_p if m["fila"] == n for c in m["columnas"]]
        salida.append({
            "sku": sku, "color": f[2], "unidad": "m",
            "WH": f[3], "TRANS": f[4], "AMSF": f[5], "ME": f[6],
            "contados": contados,
            "contado_por_almacen": dict(contado_por_sku.get(sku, {})),
            "contado": f[7], "diferencia": f[8],
            "rollos": f[9], "cortadas": f[10],
            "quien": f[11], "incidencia": f[12],
            "fotos": fotos_por_sku.get(sku, []),
        })
    return salida


def corregir_existencias_hoja(folio, skus):
    """Reescribe en la pestaña AUDITORIAS las columnas WH, TRANS, FLEX y MERMA de un folio con lo que Odoo
    tiene DISPONIBLE PARA USO ahora, y el recibidor recalcula la Diferencia. Para auditorias que se pegaron
    con "a la mano" (Miguel, 2/12/2026). Odoo solo lectura; en el Sheets solo cambian esas celdas."""
    if not ODOO.get("ok"):
        return {"ok": False, "error": "Sin conexión a Odoo."}
    filas, avisos = [], []
    for sku in sorted({(s or "").strip().upper() for s in skus if s}):
        c = consultar_sku(sku)
        if not c.get("ok"):
            avisos.append(sku + ": " + str(c.get("error") or "no se pudo consultar"))
            continue
        fila = {"sku": sku}
        for nom, w in (c.get("almacenes") or {}).items():
            cod = codigo_almacen(nom)
            if cod in ORDEN_ALMACENES:
                disp = w.get("disponible")
                fila[cod] = entero_si_se_puede((disp if disp is not None else w.get("aMano")) or 0)
        filas.append(fila)
    if not filas:
        return {"ok": False, "error": "No pude consultar ningún SKU.", "avisos": avisos}
    r = hablar_con_sheets({"accion": "corregir_existencias", "folio": folio, "filas": filas})
    if not r.get("ok"):
        if "desconocida" in str(r.get("error") or "").lower():
            r["error"] = "El recibidor publicado no sabe corregir existencias: pega la versión 6.2 en Apps Script."
        return {"ok": False, "error": r.get("error") or "El Sheets no aceptó la corrección.", "avisos": avisos}
    return {"ok": True, "corregidos": r.get("corregidos", 0), "filas": filas, "avisos": avisos}


def marcar_contados_hoja(folio, almacenes, skus=None):
    """Sombrea en la hoja los almacenes contados de un folio ya pegado (recibidor v6.6), para
    auditorias que se acomodaron a mano y quedaron sin el verde; sin el verde la pantalla del
    Registro no sabe que almacen se conto (Miguel, 3/12/2026). almacenes = ["WH", "TRANS", ...]."""
    codigos = [codigo_almacen(a) for a in (almacenes or []) if a]
    if not folio or not codigos:
        return {"ok": False, "error": "Falta el folio o los almacenes."}
    r = hablar_con_sheets({"accion": "marcar_contados", "folio": folio, "almacenes": codigos,
                           "skus": [s for s in (skus or []) if s]})
    if not r.get("ok"):
        if "desconocida" in str(r.get("error") or "").lower():
            r["error"] = "El recibidor publicado no sabe marcar contados: pega la versión 6.6 en Apps Script."
        return {"ok": False, "error": r.get("error") or "El Sheets no aceptó la marca."}
    return {"ok": True, "marcados": r.get("marcados", 0), "almacenes": codigos}


def fotos_para_sheets(registro, foto_por_fila):
    """Las fotos de las incidencias, para que el Sheets las suba a Drive y pegue el enlace en su fila."""
    fotos = []
    folio = (registro.get("nombre") or "Auditoria").replace("/", "-")
    renglones = registro.get("renglones") or []
    for fila, i in sorted(foto_por_fila.items()):
        r = renglones[i]
        rel = r.get("fotoArchivo")
        if not rel:
            continue
        ruta = os.path.join(BASE, rel.replace("/", os.sep))
        if not os.path.exists(ruta):
            continue
        try:
            with open(ruta, "rb") as f:
                datos = f.read()
            if len(datos) > 3 * 1024 * 1024:      # fotos enormes: mejor no mandarlas
                continue
            es_png = ruta.lower().endswith(".png")
            fotos.append({
                "fila": fila,
                "b64": base64.b64encode(datos).decode("ascii"),
                "tipo": "image/png" if es_png else "image/jpeg",
                "nombre": folio + " " + (r.get("sku") or "SKU") +
                          (".png" if es_png else ".jpg"),
                "ancho": r.get("fotoAncho") or 4,
                "alto": r.get("fotoAlto") or 3,
            })
        except Exception:
            pass
    return fotos


def enviar_a_sheets(registro):
    """Pega la auditoria en la pestaña AUDITORIAS (un renglon por SKU) y los pisos en metros en la
    pestaña PISOS (recibidor v6.7), y sube las fotos."""
    filas, marcas, foto_por_fila, enlaces = filas_para_sheets(registro)
    filas_p, marcas_p, foto_por_fila_p, enlaces_p = filas_pisos_para_sheets(registro)
    if not filas and not filas_p:
        return {"ok": False, "error": "La auditoría no trae renglones."}
    cuerpo = {"accion": "pegar", "filas": filas, "marcas": marcas, "enlaces": enlaces,
              "fotos": fotos_para_sheets(registro, foto_por_fila)}
    if filas_p:
        cuerpo.update({"filas_pisos": filas_p, "marcas_pisos": marcas_p, "enlaces_pisos": enlaces_p,
                       "fotos_pisos": fotos_para_sheets(registro, foto_por_fila_p)})
    r = hablar_con_sheets(cuerpo)
    if not r.get("ok"):
        err = r.get("error") or "El Sheets no aceptó los datos."
        if filas_p and not filas and "no llegaron" in err.lower():
            err = "El recibidor publicado no conoce la pestaña PISOS: pega la versión 6.7 en Apps Script."
        return {"ok": False, "error": err}
    salida = {"ok": True, "pegadas": r.get("pegadas", len(filas))}
    if filas_p:
        salida["pegadas_pisos"] = r.get("pegadas_pisos", 0)
        if not r.get("pegadas_pisos"):
            salida["avisos"] = ["Los pisos en metros no se pegaron: el recibidor publicado no conoce la pestaña PISOS (pega la versión 6.7)."]
    if "fotos" in r:
        salida["fotos"] = r.get("fotos")
    else:
        salida["version_vieja"] = True
    # El recibidor regresa la fila de la hoja; aqui se traduce al renglon de la auditoria.
    urls = []
    for u in (r.get("urls") or []):
        try:
            i = (foto_por_fila_p if u.get("piso") else foto_por_fila).get(int(u.get("fila")))
        except Exception:
            i = None
        if i is not None and u.get("url"):
            urls.append({"fila": i, "url": u.get("url")})
    if urls:
        salida["urls"] = urls
    if r.get("avisos"):
        salida["avisos"] = (salida.get("avisos") or []) + list(r.get("avisos"))
    if r.get("version"):
        salida["version"] = r.get("version")
    return salida


def guardar_enlaces_y_borrar_fotos(ident, subida):
    """Guarda el enlace de Drive en cada renglon y borra la foto de esta computadora.

    La foto solo se borra de aqui cuando el Sheets ya confirmo que la tiene.
    Si algo fallo, la foto se queda para no perderla.
    """
    enlaces = {}
    for u in (subida.get("urls") or []):
        try:
            if u.get("url"):
                enlaces[int(u.get("fila"))] = u.get("url")
        except Exception:
            pass
    if not enlaces:
        return 0
    registro = leer_registro(ident)
    if not registro:
        return 0
    borradas = 0
    for i, r in enumerate(registro.get("renglones") or []):
        enlace = enlaces.get(i)
        if not enlace:
            continue
        r["fotoUrl"] = enlace
        rel = r.get("fotoArchivo")
        if rel:
            try:
                os.remove(os.path.join(BASE, rel.replace("/", os.sep)))
                borradas += 1
            except Exception:
                pass
            r.pop("fotoArchivo", None)
    carpeta = os.path.join(FOTOS, ident)
    try:
        if os.path.isdir(carpeta) and not os.listdir(carpeta):
            os.rmdir(carpeta)
    except Exception:
        pass
    with open(os.path.join(REGISTROS, ident + ".json"), "w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, indent=2)
    return borradas


def escribir_local(registro):
    """Copia de trabajo en REGISTROS (en Render se borra con cada deploy; la memoria es el Drive)."""
    try:
        os.makedirs(REGISTROS, exist_ok=True)
        with open(os.path.join(REGISTROS, registro["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(registro, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def marcar(ident, campo, valor):
    r = leer_registro(ident)
    if not r:
        return
    r[campo] = valor
    escribir_local(r)


def marcar_sheets(ident, resultado):
    marcar(ident, "sheets", resultado)


# ---------------------------------------------------------------- registro en Drive
# El disco de Render se borra en cada deploy, asi que la memoria del registro vive en Drive:
# un JSON por auditoria en la carpeta "AUDITOR - REGISTROS" y un indice en la pestaña oculta INDICE
# del Sheets (hasta el 2/12/2026 se llamaba REGISTRO; el recibidor v6.5 la crea y la vuelve a llenar
# desde Drive si falta). Todo pasa por el recibidor de Apps Script (hablar_con_sheets).
CAMPOS_LISTA = ("id", "nombre", "parte", "guardado", "hora", "fecha", "fecha_corta",
                "modo", "almacenes", "quien", "dispositivo", "concepto", "sheets",
                "total_renglones", "skus", "con_diferencia", "piezas_contadas", "incidencias")


def hay_drive():
    return bool(config_sheets()[0])


def drive_guardar(registro):
    """Sube la auditoria completa al Drive y su renglon al indice."""
    r = hablar_con_sheets({"accion": "guardar_registro", "registro": registro}, timeout=60)
    if r.get("ok"):
        return {"ok": True, "archivo": r.get("archivo")}
    return {"ok": False, "error": r.get("error") or "El Drive no aceptó la auditoría."}


def drive_listar(incluir_borradas=False):
    """Lista del indice en Drive, o None si no contesto (entonces se usa lo local)."""
    r = hablar_con_sheets({"accion": "listar", "borradas": bool(incluir_borradas)})
    if not r.get("ok"):
        return None
    return r.get("registros") or []


def drive_leer(ident):
    r = hablar_con_sheets({"accion": "leer", "id": ident})
    if r.get("ok") and r.get("registro"):
        return r["registro"]
    return None


def drive_borrar(ident, folio=""):
    """Mueve el archivo a BORRADOS, marca el indice y (recibidor v6.4) pasa los renglones del folio
    de AUDITORIAS a la pestaña BORRADAS."""
    r = hablar_con_sheets({"accion": "borrar", "id": ident, "folio": folio or ""})
    return bool(r.get("ok")), (r.get("error") or "")


def buscar_duplicados(skus):
    """Auditorias de HOY que ya traen alguno de estos SKU (aviso de duplicado, Miguel 2/12/2026).
    Regresa una lista con id, nombre, hora, quien, cuantos SKU coinciden y cuantos tiene cada una."""
    mios = {(s or "").strip().upper() for s in skus if s}
    if not mios:
        return []
    ahora = datetime.now()
    hoy_iso, hoy_corta = ahora.strftime("%Y-%m-%d"), ahora.strftime("%d/%m/%Y")
    salida = []
    for r in lista_registros():
        fecha = str(r.get("fecha") or "")[:10]
        if fecha != hoy_iso and str(r.get("fecha_corta") or "") != hoy_corta \
                and not str(r.get("guardado") or "").startswith(hoy_iso):
            continue
        reg = leer_registro(r.get("id") or "")
        if not reg:
            continue
        suyos = {(x.get("sku") or "").strip().upper() for x in (reg.get("renglones") or []) if x.get("sku")}
        coinciden = sorted(mios & suyos)
        if not coinciden:
            continue
        salida.append({"id": reg.get("id"), "nombre": reg.get("nombre") or "", "hora": reg.get("hora") or "",
                       "guardado": reg.get("guardado") or "", "quien": reg.get("quien") or "",
                       "coinciden": len(coinciden), "skus_coinciden": coinciden[:12],
                       "total": len(suyos), "nuevos": len(mios),
                       "auditado": ((reg.get("auditado") or {}).get("nombre") or "")})
    # Primero la que mas coincide y, a igual coincidencia, la mas reciente (esa es la que se ofrece reemplazar).
    salida.sort(key=lambda d: (d["coinciden"], d["guardado"]), reverse=True)
    return salida


# ---------------------------------------------------------------- responsiva en PDF
# Documento formal de los ajustes que salen de una auditoria, con el mismo espiritu que las
# responsivas de Contabilidad: folio, renglones con diferencia, firmas. Se arma con reportlab
# desde el mismo JSON de la auditoria y se guarda en Drive (carpeta AUDITOR - RESPONSIVAS).
# Firma automatica de Control Interno en la responsiva.
# La imagen de la firma NO va al repositorio: en la computadora se lee del archivo
# firma_control_interno.png junto al programa (esta en .gitignore); en Render, de la variable
# AUDITOR_FIRMA_B64 (el PNG en base64). El nombre sale de AUDITOR_FIRMANTE.
FIRMANTE_CI = os.environ.get("AUDITOR_FIRMANTE", "Miguel Ángel Ramírez García")
RUTA_FIRMA = os.path.join(BASE, "firma_control_interno.png")


def firma_control_interno():
    """Bytes del PNG de la firma, o None si no hay."""
    b64 = (os.environ.get("AUDITOR_FIRMA_B64") or "").strip()
    if b64:
        try:
            return base64.b64decode(b64)
        except Exception:
            pass
    if os.path.exists(RUTA_FIRMA):
        try:
            with open(RUTA_FIRMA, "rb") as f:
                return f.read()
        except Exception:
            pass
    return None


def folio_responsiva(registro):
    fecha = (registro.get("fecha") or "").replace("-", "")
    return "RESP-CI-" + fecha + "-P" + str(registro.get("parte") or 1)


def filas_responsiva(registro, todo=False):
    """Renglones que van a la responsiva: los que tienen diferencia (o todos, con todo=True).
    Mismos numeros que el Registro y que la hoja AUDITORIAS (Miguel, 2/12/2026): un renglon por SKU,
    Odoo = WH + TRANS + FLEX + MERMA disponibles al contar, Contado = total contado y Diferencia =
    Contado menos esa suma. Antes se restaba renglon por renglon contra el almacen contado y, si todo
    el conteo se capturo en WH, salian +117 en el PDF cuando el Registro decia +32."""
    nombres = {}
    for r in registro.get("renglones") or []:
        sku = (r.get("sku") or "").strip().upper()
        if r.get("nombre") and sku not in nombres:
            nombres[sku] = r["nombre"]
    out = []
    for p in renglones_por_sku(registro):
        if p["contado"] == "":
            continue
        dif = p["diferencia"] if p["diferencia"] != "" else 0
        foto = (p.get("fotos") or [""])[0]
        if not todo and dif == 0 and not p.get("incidencia") and not foto:
            continue
        odoo = sum((p.get(c) or 0) for c in ("WH", "TRANS", "AMSF", "ME") if isinstance(p.get(c), (int, float)))
        fila = {"sku": p["sku"], "nombre": nombres.get(p["sku"], "") or p.get("color") or "",
                "almacen": " + ".join({"AMSF": "FLEX", "ME": "MERMA"}.get(c, c) for c in (p.get("contados") or [])),
                "odoo": entero_si_se_puede(odoo), "contado": entero_si_se_puede(p["contado"]),
                "dif": entero_si_se_puede(dif), "nota": p.get("incidencia") or "",
                "foto": foto, "quien": p.get("quien") or ""}
        # Pisos en metros: la unidad va en el PDF y el detalle de rollos y cortadas en la nota.
        if p.get("unidad") == "m":
            fila["unidad"] = "m"
            detalle = [("Rollos " + p["rollos"]) if p.get("rollos") else "",
                       ("Cortadas " + p["cortadas"]) if p.get("cortadas") else ""]
            fila["nota"] = " · ".join([d for d in detalle if d] + ([fila["nota"]] if fila["nota"] else []))
        out.append(fila)
    return out


# Clausula que va en toda responsiva, antes de las firmas (pedida por Miguel el 2/12/2026).
CLAUSULA_AJUSTES = (
    "La presente auditoría queda sujeta a cualquier ajuste, aclaración o corrección posterior que resulte de la "
    "revisión de los conteos o de los movimientos de inventario, siempre con el consentimiento de ambas partes, "
    "Control Interno y Almacén. Ningún ajuste derivado de este documento se aplicará en Odoo sin la conformidad "
    "de las dos áreas, y toda modificación quedará registrada con su folio, fecha y responsables.")


def responsiva_pdf(registro, todo=False):
    """Devuelve (bytes del PDF, folio). Necesita reportlab (viene en requirements.txt)."""
    import io
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
                                    KeepTogether, Image)

    folio = folio_responsiva(registro)
    filas = filas_responsiva(registro, todo)
    if not filas:
        # Auditoria sin diferencias: en vez de un texto, se listan los SKU contados con sus 0 diferencias
        # (pedido de Miguel, 10/12/2026).
        filas = filas_responsiva(registro, True)
    fecha_larga = registro.get("fecha_corta") or registro.get("fecha") or ""
    todas = registro.get("renglones") or []
    con_dif = [f for f in filas_responsiva(registro, True) if f["dif"] != 0]
    # Piezas sobrantes y faltantes solo de lo que se cuenta por pieza; los pisos van en metros aparte.
    sobran = sum(f["dif"] for f in con_dif if f["dif"] > 0 and not f.get("unidad"))
    faltan = -sum(f["dif"] for f in con_dif if f["dif"] < 0 and not f.get("unidad"))
    m_sobran = sum(f["dif"] for f in con_dif if f["dif"] > 0 and f.get("unidad") == "m")
    m_faltan = -sum(f["dif"] for f in con_dif if f["dif"] < 0 and f.get("unidad") == "m")

    negro, gris, grisclaro = colors.black, colors.HexColor("#595959"), colors.HexColor("#F2F2F2")
    st_titulo = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15, alignment=TA_CENTER, spaceAfter=2)
    st_sub = ParagraphStyle("s", fontName="Helvetica", fontSize=9, alignment=TA_CENTER, textColor=gris, spaceAfter=10)
    st_texto = ParagraphStyle("x", fontName="Helvetica", fontSize=8.5, leading=11, alignment=TA_JUSTIFY, spaceAfter=8)
    st_celda = ParagraphStyle("c", fontName="Helvetica", fontSize=7.5, leading=9)
    st_celda_b = ParagraphStyle("cb", fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=colors.white)
    st_firma_t = ParagraphStyle("ft", fontName="Helvetica-Bold", fontSize=8.5, leading=11)
    st_firma = ParagraphStyle("f", fontName="Helvetica", fontSize=8.5, leading=13)
    st_pie = ParagraphStyle("p", fontName="Helvetica", fontSize=7, textColor=gris)

    def esc(t):
        return (str(t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(gris)
        canvas.drawString(1.8 * cm, 1.2 * cm, folio + "  ·  AUDITOR, Control Interno  ·  Odoo en solo lectura: los ajustes los aplica Almacén.")
        canvas.drawRightString(letter[0] - 1.8 * cm, 1.2 * cm, "Página " + str(doc.page))
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                            topMargin=1.6 * cm, bottomMargin=1.8 * cm, title=folio,
                            author="Control Interno", subject="Responsiva de ajustes de auditoría")
    el = []
    el.append(Paragraph("RESPONSIVA DE AJUSTES DE AUDITORÍA", st_titulo))
    el.append(Paragraph("Folio: " + folio + "   |   Fecha de emisión: " + esc(fecha_larga) +
                        "   |   Auditoría: " + esc(registro.get("nombre") or ""), st_sub))
    el.append(Paragraph(
        "El presente documento deja constancia de que las diferencias descritas a continuación fueron "
        "identificadas por el área de Control Interno durante la auditoría física de existencias contra Odoo, "
        "en presencia del personal de Almacén. Con la firma de ambas áreas se autoriza a Almacén a realizar "
        "los ajustes de inventario indicados, y Control Interno verificará su aplicación en Odoo. "
        "La columna Odoo (suma) es lo disponible para uso en WH, TRANS, FLEX y MERMA al momento del conteo; "
        "la Diferencia es el total contado menos esa suma, igual que en el Registro.", st_texto))

    datos = [
        ["Tipo de auditoría", registro.get("modo") or "", "Almacenes", registro.get("almacenes") or ""],
        ["Contó", registro.get("quien") or "", "Desde", registro.get("dispositivo") or ""],
        ["Guardada", registro.get("guardado") or "", "SKU auditados", str(len(filas_responsiva(registro, True)))],
        ["Con diferencia", str(len(con_dif)), "Piezas sobrantes / faltantes", "+%s / -%s" % (
            entero_si_se_puede(sobran), entero_si_se_puede(faltan))],
    ]
    if m_sobran or m_faltan:
        datos.append(["", "", "Metros de piso sobrantes / faltantes", "+%s m / -%s m" % (
            metros_si_se_puede(m_sobran), metros_si_se_puede(m_faltan))])
    t = Table([[Paragraph(esc(c), st_celda) for c in fila] for fila in datos],
              colWidths=[3.3 * cm, 5.6 * cm, 4.2 * cm, 4.6 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), grisclaro), ("BACKGROUND", (2, 0), (2, -1), grisclaro),
        ("BOX", (0, 0), (-1, -1), 0.5, gris), ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BFBFBF")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    el.append(t)
    el.append(Spacer(1, 10))

    enc = ["SKU", "Producto", "Contado en", "Odoo (suma)", "Contado", "Diferencia", "Incidencia"]
    cuerpo = [[Paragraph(e, st_celda_b) for e in enc]]
    for f in filas:
        inc = esc(f["nota"])
        if f["foto"]:
            inc += (" " if inc else "") + '<link href="' + esc(f["foto"]) + '" color="#1a56db">ver foto</link>'
        dif = f["dif"]
        u = (" " + f["unidad"]) if f.get("unidad") else ""          # pisos: metros
        dif_txt = ("+" if isinstance(dif, (int, float)) and dif > 0 else "") + str(dif) + u
        cuerpo.append([Paragraph(esc(f["sku"]), st_celda), Paragraph(esc(f["nombre"]), st_celda),
                       Paragraph(esc(f["almacen"]), st_celda), Paragraph(str(f["odoo"]) + u, st_celda),
                       Paragraph(str(f["contado"]) + u, st_celda), Paragraph(dif_txt, st_celda),
                       Paragraph(inc, st_celda)])
    if len(cuerpo) == 1:
        cuerpo.append([Paragraph("Sin diferencias: la auditoría cuadró con Odoo.", st_celda), "", "", "", "", "", ""])
    tabla = Table(cuerpo, colWidths=[3.4 * cm, 4.6 * cm, 1.6 * cm, 1.5 * cm, 1.6 * cm, 1.8 * cm, 3.2 * cm], repeatRows=1)
    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), negro), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, negro), ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#BFBFBF")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (3, 1), (5, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for i in range(1, len(cuerpo)):
        if i % 2 == 0:
            estilo.append(("BACKGROUND", (0, i), (-1, i), grisclaro))
    if len(cuerpo) == 2 and not filas:
        estilo.append(("SPAN", (0, 1), (-1, 1)))
    tabla.setStyle(TableStyle(estilo))
    el.append(tabla)
    el.append(Spacer(1, 18))

    def bloque_firma(titulo, nombre):
        return [Paragraph("_" * 46, st_firma), Paragraph(titulo, st_firma_t),
                Paragraph("Nombre: " + (esc(nombre) if nombre else "_" * 28), st_firma),
                Paragraph("Firma: ____________________   Fecha: __________", st_firma), Spacer(1, 10)]

    def bloque_firma_ci():
        """Bloque de Control Interno ya firmado: imagen de la firma, nombre y fecha de emision."""
        ahora = datetime.now().strftime("%d/%m/%Y %H:%M")
        png = firma_control_interno()
        bloque = []
        if png:
            try:
                lector = ImageReader(io.BytesIO(png))
                w, h = lector.getSize()
                alto = 1.7 * cm
                ancho = alto * (w / float(h)) if h else 4 * cm
                if ancho > 5.5 * cm:
                    ancho, alto = 5.5 * cm, 5.5 * cm * (h / float(w))
                img = Image(io.BytesIO(png), width=ancho, height=alto)
                img.hAlign = "LEFT"
                bloque.append(img)
            except Exception:
                png = None
        bloque += [Paragraph("_" * 46, st_firma), Paragraph("Elaboró — Control Interno", st_firma_t),
                   Paragraph("Nombre: " + esc(FIRMANTE_CI), st_firma)]
        if png:
            bloque.append(Paragraph("Firmado electrónicamente desde el AUDITOR el " + ahora, st_firma))
        else:
            bloque.append(Paragraph("Firma: ____________________   Fecha: " + ahora[:10], st_firma))
        bloque.append(Spacer(1, 10))
        return bloque

    def bloque_firma_auditado(aud):
        """Bloque de Almacén ya firmado desde el telefono: firma, nombre, fecha y texto de enterado."""
        bloque = []
        png = None
        try:
            png = base64.b64decode(aud["firma"].split(",", 1)[1])
        except Exception:
            png = None
        if png:
            try:
                lector = ImageReader(io.BytesIO(png))
                w, h = lector.getSize()
                alto = 1.7 * cm
                ancho = alto * (w / float(h)) if h else 4 * cm
                if ancho > 5.5 * cm:
                    ancho, alto = 5.5 * cm, 5.5 * cm * (h / float(w))
                img = Image(io.BytesIO(png), width=ancho, height=alto)
                img.hAlign = "LEFT"
                bloque.append(img)
            except Exception:
                png = None
        cuando = aud.get("fecha") or ""
        try:
            cuando = datetime.strptime(cuando, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass
        bloque += [Paragraph("_" * 46, st_firma), Paragraph("Recibió de enterado — Almacén", st_firma_t),
                   Paragraph("Nombre: " + esc(aud.get("nombre") or ""), st_firma),
                   Paragraph(("Firmó de enterado desde el AUDITOR el " if png else "Registrado como auditado el ") + esc(cuando), st_firma)]
        if aud.get("texto"):
            bloque.append(Paragraph("<i>" + esc(aud["texto"]) + "</i>", st_pie))
        bloque.append(Spacer(1, 10))
        return bloque

    # Clausula de ajustes (Miguel, 2/12/2026): la auditoria queda sujeta a ajustes posteriores, siempre
    # con el consentimiento de las dos partes. Va pegada a las firmas para que se firme con ella a la vista.
    st_clausula_t = ParagraphStyle("ct", fontName="Helvetica-Bold", fontSize=8.5, leading=11, spaceAfter=2)
    auditado = registro.get("auditado") or {}
    firmas = []
    firmas.append(Paragraph("Condiciones de la auditoría", st_clausula_t))
    firmas.append(Paragraph(CLAUSULA_AJUSTES, st_texto))
    firmas.append(Spacer(1, 6))
    firmas += bloque_firma_ci()
    if auditado.get("nombre"):
        firmas += bloque_firma_auditado(auditado)
    else:
        firmas += bloque_firma("Recibió para ajuste — Almacén", "")
    # La nota final viaja junto con las firmas para que nunca quede sola en una pagina.
    firmas.append(Paragraph("Generado por el AUDITOR el " + datetime.now().strftime("%d/%m/%Y %H:%M") +
                            ". Odoo en solo lectura: este documento no modifica inventario.", st_pie))
    el.append(KeepTogether(firmas))
    doc.build(el, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue(), folio


def drive_guardar_pdf(ident, folio, datos):
    """Sube el PDF a la carpeta de Drive AUDITOR - RESPONSIVAS y regresa {ok, url, archivo}."""
    r = hablar_con_sheets({"accion": "guardar_pdf", "id": ident, "nombre": folio + ".pdf",
                           "b64": base64.b64encode(datos).decode("ascii")}, timeout=60)
    if r.get("ok") and r.get("url"):
        return {"ok": True, "url": r["url"], "archivo": r.get("archivo")}
    return {"ok": False, "error": r.get("error") or "El Drive no aceptó el PDF."}


# ---------------------------------------------------------------- registro
# Ids propios (fecha-hora-azar) y los que el recibidor arma desde la pestaña AUDITORIAS (hoja-...).
ID_VALIDO = re.compile(r"^(\d{8}-\d{4}-[0-9a-f]{4}|hoja-[A-Za-z0-9._-]{1,80})$")


def guardar_fotos(ident, renglones):
    """Saca las fotos del renglón y las deja como archivo .jpg junto al registro."""
    salida = []
    n = 0
    for r in renglones:
        r = dict(r)
        foto = r.pop("foto", None)
        if foto and isinstance(foto, str) and foto.startswith("data:image"):
            try:
                cabeza, cuerpo = foto.split(",", 1)
                ext = "png" if "png" in cabeza else "jpg"
                n += 1
                carpeta = os.path.join(FOTOS, ident)
                os.makedirs(carpeta, exist_ok=True)
                limpio = re.sub(r"[^A-Za-z0-9._-]", "_", str(r.get("sku") or "sku"))[:40]
                nombre = "%02d_%s.%s" % (n, limpio, ext)
                with open(os.path.join(carpeta, nombre), "wb") as f:
                    f.write(base64.b64decode(cuerpo))
                r["fotoArchivo"] = "REGISTROS/FOTOS/" + ident + "/" + nombre
            except Exception:
                r.pop("fotoArchivo", None)
        salida.append(r)
    return salida


def limpiar_auditado(aud, ahora):
    """Auditado = persona de Almacén que acompañó la auditoría y firmó de enterado en el teléfono.
    Se guarda su nombre, la firma (PNG en base64, acotada) y el texto que aceptó."""
    if not isinstance(aud, dict) or not (aud.get("nombre") or "").strip():
        return None
    firma = aud.get("firma") or ""
    if not (isinstance(firma, str) and firma.startswith("data:image/png;base64,") and len(firma) < 600000):
        firma = ""
    return {"nombre": str(aud.get("nombre")).strip()[:80],
            "firma": firma,
            "texto": str(aud.get("texto") or "")[:600],
            "fecha": ahora.strftime("%Y-%m-%d %H:%M:%S")}


def siguiente_parte(fecha):
    """P1 la primera del dia, P2 la segunda, etc. Cuenta tambien las borradas,
    para que un folio nunca se repita. Pregunta al Drive porque en Render lo local
    se borra con cada deploy y el consecutivo volveria a empezar en P1."""
    mayor = 0
    if hay_drive():
        try:
            for r in (drive_listar(incluir_borradas=True) or []):
                if r.get("fecha") == fecha:
                    mayor = max(mayor, int(r.get("parte") or 0))
        except Exception:
            pass
    for carpeta in (REGISTROS, os.path.join(REGISTROS, "BORRADOS")):
        if not os.path.isdir(carpeta):
            continue
        for nombre in os.listdir(carpeta):
            if not nombre.endswith(".json"):
                continue
            ruta = os.path.join(carpeta, nombre)
            if not os.path.isfile(ruta):
                continue
            try:
                with open(ruta, encoding="utf-8") as f:
                    r = json.load(f)
            except Exception:
                continue
            if r.get("fecha") == fecha:
                try:
                    mayor = max(mayor, int(r.get("parte") or 0))
                except Exception:
                    pass
    return mayor + 1


def guardar_registro(datos):
    """Guarda una auditoria terminada como archivo dentro de REGISTROS."""
    os.makedirs(REGISTROS, exist_ok=True)
    ahora = datetime.now()
    ident = ahora.strftime("%Y%m%d-%H%M") + "-" + os.urandom(2).hex()
    fecha = ahora.strftime("%Y-%m-%d")
    fecha_corta = ahora.strftime("%d/%m/%Y")
    parte = siguiente_parte(fecha)
    nombre = "Auditoria-P" + str(parte) + "-" + fecha_corta
    renglones = datos.get("renglones") or []
    renglones = guardar_fotos(ident, renglones)
    try:
        completar_existencias(renglones)
    except Exception:
        pass
    auditado = limpiar_auditado(datos.get("auditado"), ahora)
    registro = {
        "id": ident,
        "nombre": nombre,
        "parte": parte,
        "guardado": ahora.strftime("%Y-%m-%d %H:%M:%S"),
        "hora": ahora.strftime("%H:%M"),
        "fecha": fecha,
        "fecha_corta": fecha_corta,
        "modo": datos.get("modo") or "",
        "almacenes": datos.get("almacenes") or "",
        "quien": datos.get("quien") or "-",
        "concepto": datos.get("concepto") or "",
        "dispositivo": datos.get("dispositivo") or "",
        "auditado": auditado,
        "renglones": renglones,
        "total_renglones": len(renglones),
        "skus": len({(r.get("sku") or "").strip().upper() for r in renglones if r.get("sku")}),
        "con_diferencia": sum(1 for r in renglones
                              if (r.get("contado") or 0) != disponible_de(r)),
        # Los pisos se cuentan en metros (unidad "m"): no se mezclan con las piezas.
        "piezas_contadas": sum((r.get("contado") or 0) for r in renglones if r.get("unidad") != "m"),
        "metros_contados": round(sum((r.get("contado") or 0) for r in renglones if r.get("unidad") == "m"), 2),
        "incidencias": sum(1 for r in renglones if r.get("nota") or r.get("fotoArchivo")),
    }
    with open(os.path.join(REGISTROS, ident + ".json"), "w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, indent=2)
    return registro


def lista_local():
    if not os.path.isdir(REGISTROS):
        return []
    out = []
    for nombre in os.listdir(REGISTROS):
        if not nombre.endswith(".json"):
            continue
        if not os.path.isfile(os.path.join(REGISTROS, nombre)):
            continue
        try:
            with open(os.path.join(REGISTROS, nombre), encoding="utf-8") as f:
                r = json.load(f)
            out.append({k: r.get(k) for k in CAMPOS_LISTA})
        except Exception:
            pass
    return out


def lista_registros():
    """Lo que hay en Drive mas lo local que todavia no llego al Drive. Sin Drive, solo lo local."""
    locales = lista_local()
    out = locales
    if hay_drive():
        drive = drive_listar()
        if drive is not None:
            vistos = {r.get("id") for r in drive}
            out = list(drive) + [r for r in locales if r.get("id") not in vistos]
    out.sort(key=lambda r: r.get("guardado") or "", reverse=True)
    return out


def borrar_registro(ident, clave):
    """No borra de verdad: mueve el archivo a REGISTROS\\BORRADOS y, en Drive, a la carpeta
    BORRADOS (el renglon del indice queda marcado), por si hay que recuperarlo."""
    if clave != CLAVE_PARA_BORRAR:
        return {"ok": False, "error": "Contraseña incorrecta."}
    if not ID_VALIDO.match(ident or ""):
        return {"ok": False, "error": "Auditoría no válida."}
    # El folio sirve para que el recibidor mueva tambien los renglones de la hoja (v6.4).
    try:
        folio = (leer_registro(ident) or {}).get("nombre") or ""
    except Exception:
        folio = ""
    origen = os.path.join(REGISTROS, ident + ".json")
    habia_local = os.path.exists(origen)
    if habia_local:
        papelera = os.path.join(REGISTROS, "BORRADOS")
        os.makedirs(papelera, exist_ok=True)
        destino = os.path.join(papelera, ident + ".json")
        if os.path.exists(destino):
            os.remove(destino)
        os.replace(origen, destino)
        carpeta = os.path.join(FOTOS, ident)
        if os.path.isdir(carpeta):
            papelera_fotos = os.path.join(papelera, "FOTOS")
            os.makedirs(papelera_fotos, exist_ok=True)
            destino_fotos = os.path.join(papelera_fotos, ident)
            if os.path.isdir(destino_fotos):
                for f in os.listdir(destino_fotos):
                    os.remove(os.path.join(destino_fotos, f))
                os.rmdir(destino_fotos)
            os.replace(carpeta, destino_fotos)
    en_drive, error_drive = (False, "")
    if hay_drive():
        # Las "hoja-..." no tienen archivo en Drive, pero sus renglones si se mueven a BORRADAS.
        en_drive, error_drive = drive_borrar(ident, folio)
    if not habia_local and not en_drive:
        return {"ok": False, "error": error_drive or "Esa auditoría ya no está."}
    print("  Auditoria borrada: " + ident + (" (" + folio + ")" if folio else "") + "  (quedo en " +
          ("Drive/BORRADOS" if en_drive else "REGISTROS\\BORRADOS") + ")")
    return {"ok": True, "folio": folio}


def leer_registro(ident):
    """Primero la copia local (rapida); si no esta (Render recien desplegado), se baja del Drive
    y se deja una copia local para las siguientes veces."""
    if not ID_VALIDO.match(ident or ""):
        return None
    ruta = os.path.join(REGISTROS, ident + ".json")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    if not hay_drive():
        return None
    r = drive_leer(ident)
    if r and r.get("id") == ident and not ident.startswith("hoja-"):
        escribir_local(r)
    return r


# ---------------------------------------------------------------- red
def ips_locales():
    import socket
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


PAGINA_CODIGO = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>AUDITOR</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@300;600;900&display=swap" rel="stylesheet">
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#eaf0f5;font-family:Montserrat,Arial,sans-serif;font-weight:300;color:#000;padding:24px}
.c{background:#fff;border-radius:14px;padding:34px 28px;max-width:360px;width:100%;text-align:center}
h1{font-weight:900;font-size:30px;margin:0;letter-spacing:-.02em;text-transform:uppercase}
p{font-size:13px;color:rgba(0,0,0,.55);margin:10px 0 26px}
input{width:100%;padding:15px;font-size:24px;font-weight:900;text-align:center;letter-spacing:.4em;
border:1px solid rgba(0,0,0,.3);border-radius:9px;font-family:inherit}
button{width:100%;margin-top:14px;padding:15px;border:none;border-radius:9px;background:#000;color:#fff;
font-family:inherit;font-weight:700;font-size:12px;letter-spacing:.12em;text-transform:uppercase;cursor:pointer}
</style></head><body><form class="c" method="get" action="/">
<h1>Auditor</h1><p>Control Interno · CeroCero<br>Escribe el código de acceso</p>
<input name="c" inputmode="numeric" autocomplete="off" autofocus placeholder="0000">
<button type="submit">Entrar</button></form></body></html>"""


# ---------------------------------------------------------------- servidor
# ---------------------------------------------------------------- recepciones (10/12/2026)
# Pendientes = recepciones de órdenes de compra en estado "Lista" en Odoo (solo lectura).
# Supervisadas = las que Miguel revisó y están correctas; se guardan en REGISTROS/RECEPCIONES
# (más una semilla con las ya revisadas, que viaja con el programa).
RECEP_NOTAS = os.path.join(BASE, "recepciones_notas.json")      # alertas y enlaces de Slack por OC
RECEP_SEMILLA = os.path.join(BASE, "recepciones_semilla.json")  # supervisadas de arranque
RECEP_DIR = os.path.join(REGISTROS, "RECEPCIONES")
RECEP_SUP = os.path.join(RECEP_DIR, "supervisadas.json")


def _json_archivo(ruta, defecto):
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto


def _num(v):
    try:
        v = float(v)
    except Exception:
        return 0
    return int(v) if v == int(v) else round(v, 2)


def _dias_desde(fecha_odoo):
    try:
        return (datetime.utcnow() - datetime.strptime(str(fecha_odoo)[:19], "%Y-%m-%d %H:%M:%S")).days
    except Exception:
        return None


def supervisadas_guardadas():
    propias = _json_archivo(RECEP_SUP, {})
    quitadas = set(propias.get("quitadas") or [])
    vistas = {}
    for r in (_json_archivo(RECEP_SEMILLA, []) or []) + (propias.get("supervisadas") or []):
        if r.get("picking"):
            vistas[r["picking"]] = r
    lista = [r for k, r in vistas.items() if k not in quitadas]
    lista.sort(key=lambda r: r.get("fecha") or "", reverse=True)
    return lista


def consultar_recepciones():
    """Pendientes de validar (Odoo en vivo, solo lectura) y supervisadas."""
    notas = _json_archivo(RECEP_NOTAS, {})
    sup = supervisadas_guardadas()
    sup_picks = {r["picking"] for r in sup}
    picks = leer("stock.picking", "search_read",
                 [["picking_type_code", "=", "incoming"], ["state", "=", "assigned"], ["origin", "=like", "P%"]],
                 fields=["name", "partner_id", "origin", "scheduled_date"], order="scheduled_date asc")
    ocs = sorted({p["origin"] for p in picks if p.get("origin")})
    pos = leer("purchase.order", "search_read", [["name", "in", ocs]],
               fields=["name", "partner_id", "date_order", "amount_total", "receipt_status"]) if ocs else []
    po_por = {o["name"]: o for o in pos}
    lineas = leer("purchase.order.line", "search_read",
                  [["order_id", "in", [o["id"] for o in pos]], ["display_type", "=", False]],
                  fields=["order_id", "product_qty", "qty_received", "price_unit"]) if pos else []
    hechas = leer("stock.picking", "search_read",
                  [["picking_type_code", "=", "incoming"], ["state", "=", "done"], ["origin", "in", ocs]],
                  fields=["origin", "date_done"]) if ocs else []
    filas = []
    for p in picks:
        if p["name"] in sup_picks:
            continue
        oc = p.get("origin")
        o = po_por.get(oc)
        if not o:
            continue
        ls = [l for l in lineas if l["order_id"][0] == o["id"]]
        pedido = sum(l["product_qty"] for l in ls)
        recibido = sum(l["qty_received"] for l in ls)
        h = [x["date_done"] for x in hechas if x["origin"] == oc and x.get("date_done")]
        ultima = max(h) if h else None
        alertas = []
        if any(not l["price_unit"] for l in ls):
            alertas.append("Líneas con precio $0.00 en la orden.")
        d_ped = _dias_desde(o.get("date_order"))
        if pedido > 0 and recibido == 0 and d_ped is not None and d_ped >= 7:
            alertas.append("Sin recibir nada; la orden tiene %d días." % d_ped)
        d_ult = _dias_desde(ultima) if ultima else None
        if d_ult is not None and d_ult >= 30 and recibido < pedido:
            alertas.append("Sin recepciones hace %d días; faltan %s piezas." % (d_ult, _num(pedido - recibido)))
        extra = notas.get(oc) or {}
        alertas += extra.get("alertas") or []
        filas.append({
            "picking": p["name"], "oc": oc,
            "proveedor": (o.get("partner_id") or [0, ""])[1],
            "fecha_oc": (o.get("date_order") or "")[:10],
            "total": o.get("amount_total") or 0,
            "estado_oc": o.get("receipt_status") or "",
            "pedido": _num(pedido), "recibido": _num(recibido), "falta": _num(pedido - recibido),
            "recepciones_hechas": len(h), "ultima_recepcion": (ultima or "")[:10],
            "alertas": alertas, "slack": extra.get("slack") or [],
        })
    filas.sort(key=lambda r: (0 if r["alertas"] else 1, r["fecha_oc"]))
    return {"ok": True, "pendientes": filas, "supervisadas": sup,
            "hora": datetime.now().strftime("%Y-%m-%d %H:%M")}


def _guardar_supervisadas(propias):
    os.makedirs(RECEP_DIR, exist_ok=True)
    with open(RECEP_SUP, "w", encoding="utf-8") as f:
        json.dump(propias, f, ensure_ascii=False, indent=2)


def supervisar_recepcion(datos):
    picking = (datos.get("picking") or "").strip()
    if not picking:
        return {"ok": False, "error": "Falta la recepción."}
    p = leer("stock.picking", "search_read", [["name", "=", picking]],
             fields=["name", "partner_id", "origin", "state", "date_done", "scheduled_date"], limit=1)
    if not p:
        return {"ok": False, "error": "Odoo no tiene la recepción " + picking + "."}
    p = p[0]
    oc = p.get("origin") or ""
    ls = leer("purchase.order.line", "search_read", [["order_id.name", "=", oc]],
              fields=["product_qty", "qty_received"]) if oc else []
    mov = leer("stock.move", "search_read", [["picking_id", "=", p["id"]]], fields=["quantity"])
    nota = (datos.get("nota") or "").strip()
    registro = {
        "picking": picking, "oc": oc, "proveedor": (p.get("partner_id") or [0, ""])[1],
        "fecha": (p.get("date_done") or p.get("scheduled_date") or "")[:10],
        "estado_odoo": p.get("state"),
        "pedido": _num(sum(l["product_qty"] for l in ls)),
        "recibido": _num(sum(l["qty_received"] for l in ls)),
        "piezas_esta_recepcion": _num(sum(m["quantity"] for m in mov)),
        "merma": (datos.get("merma") or "Sin merma").strip(),
        "incidencias": (datos.get("incidencias") or "Ninguna").strip(),
        "nota": nota,
        "supervisada_el": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    propias = _json_archivo(RECEP_SUP, {})
    lista = [r for r in (propias.get("supervisadas") or []) if r.get("picking") != picking]
    lista.append(registro)
    propias["supervisadas"] = lista
    propias["quitadas"] = [k for k in (propias.get("quitadas") or []) if k != picking]
    _guardar_supervisadas(propias)
    return {"ok": True, "registro": registro}


def quitar_supervisada(datos):
    picking = (datos.get("picking") or "").strip()
    propias = _json_archivo(RECEP_SUP, {})
    propias["supervisadas"] = [r for r in (propias.get("supervisadas") or []) if r.get("picking") != picking]
    quitadas = set(propias.get("quitadas") or [])
    quitadas.add(picking)
    propias["quitadas"] = sorted(quitadas)
    _guardar_supervisadas(propias)
    return {"ok": True}


class Manejador(SimpleHTTPRequestHandler):
    extensions_map = dict(SimpleHTTPRequestHandler.extensions_map,
                          **{".webmanifest": "application/manifest+json",
                             ".js": "text/javascript; charset=utf-8"})

    def __init__(self, *a, **k):
        super().__init__(*a, directory=BASE, **k)

    def log_message(self, *a):
        pass

    def _es_https(self):
        return (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"

    def _json(self, data, code=200):
        cuerpo = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _autorizado(self, ruta):
        if not CODIGO_DE_ACCESO:
            return True
        if not EN_NUBE and self.client_address[0] in ("127.0.0.1", "::1"):
            return True
        if ("auditor=" + HUELLA_CODIGO) in (self.headers.get("Cookie") or ""):
            return True
        if (parse_qs(ruta.query).get("c") or [""])[0] == CODIGO_DE_ACCESO:
            self.cookie_nueva = True
            return True
        return False

    def _pedir_codigo(self):
        cuerpo = PAGINA_CODIGO.encode("utf-8")
        self.send_response(401)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def end_headers(self):
        # que el navegador no se quede con una versión vieja de la pagina
        self.send_header("Cache-Control", "no-store, must-revalidate")
        if getattr(self, "cookie_nueva", False):
            galleta = "auditor=" + HUELLA_CODIGO + "; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax"
            if self._es_https():
                galleta += "; Secure"
            self.send_header("Set-Cookie", galleta)
            self.cookie_nueva = False
        super().end_headers()

    def do_GET(self):
        ruta = urlparse(self.path)
        self.cookie_nueva = False

        # Render pregunta aquí si el servicio está vivo. No pide código y no revela nada.
        if ruta.path == "/salud":
            return self._json({"ok": True})
        # Estado de la conexión: tampoco pide código (solo dice si Odoo contestó y su versión).
        if ruta.path == "/api/estado":
            return self._json({"ok": ODOO.get("ok", False),
                               "version": ODOO.get("version", ""),
                               "almacenes": len(ALMACENES)})
        # Archivos de la app instalable: el teléfono los baja sin mandar la cookie,
        # así que no pueden pedir código. No traen datos.
        if ruta.path in ("/manifest.webmanifest", "/sw.js") or ruta.path.startswith("/iconos/"):
            return super().do_GET()

        if not self._autorizado(ruta):
            return self._pedir_codigo()

        agente = self.headers.get("User-Agent") or ""
        # Menú principal (desde el 10/12/2026): dos entradas, Auditorías y Recepciones.
        if ruta.path in ("/", "/index.html"):
            self.path = "/inicio.html"
            return super().do_GET()
        # El AUDITOR de siempre: celular o computadora según el aparato.
        if ruta.path == "/auditorias":
            self.path = "/movil.html" if MOVIL.search(agente) else "/index.html"
            return super().do_GET()
        # Sección nueva de Recepciones.
        if ruta.path == "/recepciones":
            self.path = "/recepciones.html"
            return super().do_GET()
        if ruta.path == "/movil":
            self.path = "/movil.html"
            return super().do_GET()
        if ruta.path == "/pc":
            self.path = "/index.html"
            return super().do_GET()

        if ruta.path == "/api/registros":
            return self._json({"ok": True, "registros": lista_registros()})
        # Lista de SKU preparada para auditar (archivo lista_auditoria.json junto al programa).
        if ruta.path == "/api/lista":
            ruta_lista = os.path.join(BASE, "lista_auditoria.json")
            if not os.path.exists(ruta_lista):
                return self._json({"ok": False, "error": "No hay ninguna lista preparada."})
            try:
                with open(ruta_lista, encoding="utf-8") as f:
                    lista = json.load(f)
                return self._json({"ok": True, "lista": lista})
            except Exception as e:
                return self._json({"ok": False, "error": "No pude leer la lista: " + str(e)[:120]})
        if ruta.path == "/api/registro":
            ident = (parse_qs(ruta.query).get("id") or [""])[0]
            r = leer_registro(ident)
            if not r:
                return self._json({"ok": False, "error": "No encontré esa auditoría."}, 404)
            # Para la pantalla del Registro: un renglon por SKU como en la pestaña AUDITORIAS.
            # Las auditorias viejas no traen existencias; se completan desde Odoo (solo lectura).
            try:
                completar_existencias(r.get("renglones") or [])
            except Exception:
                pass
            try:
                r["por_sku"] = renglones_por_sku(r)
            except Exception:
                r["por_sku"] = None
            return self._json({"ok": True, "registro": r})
        # Responsiva en PDF para ver o imprimir (con todo=1 van todos los renglones, no solo los que difieren).
        if ruta.path == "/api/responsiva":
            q = parse_qs(ruta.query)
            ident = (q.get("id") or [""])[0]
            r = leer_registro(ident)
            if not r:
                return self._json({"ok": False, "error": "No encontré esa auditoría."}, 404)
            try:
                datos, folio = responsiva_pdf(r, todo=(q.get("todo") or ["0"])[0] == "1")
            except ImportError:
                return self._json({"ok": False, "error": "Falta reportlab en este servidor (pip install reportlab)."})
            except Exception as e:
                return self._json({"ok": False, "error": "No pude armar el PDF: " + str(e)[:160]})
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", 'inline; filename="' + folio + '.pdf"')
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(datos)
            return
        if ruta.path == "/api/estado":
            return self._json({"ok": ODOO.get("ok", False),
                               "version": ODOO.get("version", ""),
                               "almacenes": len(ALMACENES)})
        if ruta.path == "/api/buscar":
            q = (parse_qs(ruta.query).get("q") or [""])[0]
            try:
                return self._json({"ok": True, "resultados": buscar_sku(q)})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)[:120]})
        if ruta.path == "/api/sku":
            sku = (parse_qs(ruta.query).get("sku") or [""])[0]
            try:
                return self._json(consultar_sku(sku))
            except Exception as e:
                return self._json({"ok": False,
                                   "error": "Odoo no contestó bien: " + str(e)[:160]})
        # Recepciones pendientes de validar y supervisadas (10/12/2026)
        if ruta.path == "/api/recepciones":
            try:
                return self._json(consultar_recepciones())
            except Exception as e:
                return self._json({"ok": False,
                                   "error": "Odoo no contestó bien: " + str(e)[:160]})
        # Un color de piso completo, en metros (3/12/2026): /api/piso?familia=VIN-JAZCHO140
        if ruta.path == "/api/piso":
            fam = (parse_qs(ruta.query).get("familia") or [""])[0]
            try:
                return self._json(consultar_piso(fam))
            except Exception as e:
                return self._json({"ok": False,
                                   "error": "Odoo no contestó bien: " + str(e)[:160]})
        return super().do_GET()

    def do_POST(self):
        ruta = urlparse(self.path)
        self.cookie_nueva = False
        if not self._autorizado(ruta):
            return self._pedir_codigo()
        # Marcar o quitar una recepción como supervisada (10/12/2026). Odoo solo se consulta.
        if ruta.path in ("/api/recepciones/supervisar", "/api/recepciones/quitar"):
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            try:
                if ruta.path.endswith("/supervisar"):
                    return self._json(supervisar_recepcion(datos))
                return self._json(quitar_supervisada(datos))
            except Exception as e:
                return self._json({"ok": False, "error": "No pude guardarlo: " + str(e)[:160]})
        # Aviso de duplicado: el celular manda sus SKU y se le dice si hoy ya hay una auditoria con ellos.
        if ruta.path == "/api/duplicado":
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            try:
                return self._json({"ok": True, "duplicados": buscar_duplicados(datos.get("skus") or [])})
            except Exception as e:
                return self._json({"ok": False, "error": "No pude revisar duplicados: " + str(e)[:120]})
        # El celular pide permiso para reabrir una auditoria cerrada; la contraseña se revisa aqui.
        if ruta.path == "/api/reabrir":
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            if (datos.get("clave") or "") != CLAVE_PARA_REABRIR:
                print("  Intento de reabrir con contraseña incorrecta.")
                return self._json({"ok": False, "error": "Contraseña incorrecta."})
            print("  Auditoría reabierta en el celular.")
            return self._json({"ok": True})
        # Pasa una auditoria ya pegada en la hoja a "disponible para uso" (lo que Odoo tiene ahora).
        if ruta.path == "/api/corregir_existencias":
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            reg = leer_registro(datos.get("id") or "")
            if not reg:
                return self._json({"ok": False, "error": "No encontré esa auditoría."})
            skus = [r.get("sku") for r in (reg.get("renglones") or [])]
            return self._json(corregir_existencias_hoja(reg.get("nombre") or "", skus))
        # Sombrea en la hoja los almacenes contados de una auditoria ya pegada (recibidor v6.6).
        # Manda {"id": ... o "folio": ..., "almacenes": ["WH"], "skus": [...] (opcional)}.
        if ruta.path == "/api/marcar_contados":
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            folio = datos.get("folio") or ""
            if not folio and datos.get("id"):
                reg = leer_registro(datos.get("id") or "")
                if not reg:
                    return self._json({"ok": False, "error": "No encontré esa auditoría."})
                folio = reg.get("nombre") or ""
            return self._json(marcar_contados_hoja(folio, datos.get("almacenes") or [], datos.get("skus") or []))
        if ruta.path == "/api/subir":
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            reg = leer_registro(datos.get("id") or "")
            if not reg:
                return self._json({"ok": False, "error": "No encontré esa auditoría."})
            subida = enviar_a_sheets(reg)
            guardar_enlaces_y_borrar_fotos(reg["id"], subida)
            marcar_sheets(reg["id"], subida)
            if hay_drive() and not reg["id"].startswith("hoja-"):
                marcar(reg["id"], "drive", drive_guardar(leer_registro(reg["id"])))
            return self._json(subida)
        # Genera la responsiva y la guarda en Drive; regresa el enlace.
        if ruta.path == "/api/responsiva":
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
            except Exception:
                datos = {}
            reg = leer_registro(datos.get("id") or "")
            if not reg:
                return self._json({"ok": False, "error": "No encontré esa auditoría."})
            try:
                pdf, folio = responsiva_pdf(reg, todo=bool(datos.get("todo")))
            except ImportError:
                return self._json({"ok": False, "error": "Falta reportlab en este servidor (pip install reportlab)."})
            except Exception as e:
                return self._json({"ok": False, "error": "No pude armar el PDF: " + str(e)[:160]})
            if not hay_drive():
                return self._json({"ok": False, "folio": folio, "error": "Sin Sheets conectado: no hay Drive donde guardarla."})
            subida = drive_guardar_pdf(reg["id"], folio, pdf)
            if subida.get("ok"):
                resp = {"folio": folio, "url": subida["url"], "archivo": subida.get("archivo"),
                        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
                marcar(reg["id"], "responsiva", resp)
                if not reg["id"].startswith("hoja-"):
                    drive_guardar(leer_registro(reg["id"]))
                print("  Responsiva " + folio + " guardada en Drive.")
                return self._json({"ok": True, "folio": folio, "url": subida["url"]})
            return self._json({"ok": False, "folio": folio, "error": subida.get("error")})
        if ruta.path not in ("/api/guardar", "/api/borrar"):
            return self._json({"ok": False, "error": "Ruta desconocida."}, 404)
        try:
            largo = int(self.headers.get("Content-Length") or 0)
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
            if ruta.path == "/api/borrar":
                return self._json(borrar_registro(datos.get("id"), datos.get("clave")))
            registro = guardar_registro(datos)
            print("  Guardada: " + registro["nombre"] +
                  "  (" + str(registro["total_renglones"]) + " renglones)")
            subida = enviar_a_sheets(registro)
            borradas = guardar_enlaces_y_borrar_fotos(registro["id"], subida)
            marcar_sheets(registro["id"], subida)
            if subida.get("ok"):
                if subida.get("version_vieja"):
                    print("  Sheets: " + str(subida.get("pegadas")) + " renglones."
                          "  OJO: el codigo publicado del Sheets es el viejo,"
                          " por eso no pega fotos.")
                else:
                    print("  Sheets: " + str(subida.get("pegadas")) + " renglones, " +
                          str(subida.get("fotos")) + " fotos")
                if borradas:
                    print("    La foto quedo en Drive; se borro la copia de esta"
                          " computadora.")
                for aviso in (subida.get("avisos") or []):
                    print("    Aviso del Sheets: " + str(aviso)[:200])
            else:
                print("  Sheets: NO subio - " + str(subida.get("error")))
            # Si el auditado firmo en el telefono, la responsiva sale de una vez y se guarda en Drive.
            responsiva = None
            aud = registro.get("auditado") or {}
            if aud.get("nombre"):
                try:
                    pdf, folio = responsiva_pdf(leer_registro(registro["id"]))
                    if hay_drive():
                        sub = drive_guardar_pdf(registro["id"], folio, pdf)
                        if sub.get("ok"):
                            responsiva = {"ok": True, "folio": folio, "url": sub["url"]}
                            marcar(registro["id"], "responsiva",
                                   {"folio": folio, "url": sub["url"], "archivo": sub.get("archivo"),
                                    "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
                            print("  Responsiva " + folio + " firmada por " + aud["nombre"] + ", guardada en Drive.")
                        else:
                            responsiva = {"ok": False, "folio": folio, "error": sub.get("error")}
                    else:
                        responsiva = {"ok": False, "folio": folio, "error": "Sin Sheets conectado: no hay Drive."}
                except ImportError:
                    responsiva = {"ok": False, "error": "Falta reportlab en este servidor."}
                except Exception as e:
                    responsiva = {"ok": False, "error": "No pude armar el PDF: " + str(e)[:120]}
            # La memoria del registro es el Drive: se sube la auditoria ya con los enlaces de las fotos.
            drive = {"ok": False, "error": "Sin Sheets conectado."}
            if hay_drive():
                drive = drive_guardar(leer_registro(registro["id"]))
                marcar(registro["id"], "drive", drive)
                print("  Drive: " + ("guardada en AUDITOR - REGISTROS" if drive.get("ok")
                                     else "NO se guardo - " + str(drive.get("error"))))
            # "Es correccion": la auditoria anterior del dia se borra (Drive a BORRADOS, hoja a BORRADAS).
            # Se pide la contraseña de reabrir, porque es cambiar algo que ya estaba guardado.
            reemplazada = None
            if datos.get("reemplaza"):
                if (datos.get("clave") or "") != CLAVE_PARA_REABRIR:
                    reemplazada = {"ok": False, "id": datos.get("reemplaza"),
                                   "error": "Contraseña incorrecta: la auditoría anterior no se borró."}
                else:
                    res = borrar_registro(datos.get("reemplaza"), CLAVE_PARA_BORRAR)
                    reemplazada = {"ok": bool(res.get("ok")), "id": datos.get("reemplaza"),
                                   "folio": res.get("folio") or "", "error": res.get("error") or ""}
                    print("  Reemplaza a " + str(res.get("folio") or datos.get("reemplaza")) +
                          (": borrada" if res.get("ok") else ": NO se pudo borrar - " + str(res.get("error"))))
            return self._json({"ok": True, "id": registro["id"],
                               "nombre": registro["nombre"],
                               "guardado": registro["guardado"],
                               "sheets": subida, "drive": drive, "responsiva": responsiva,
                               "reemplazada": reemplazada})
        except Exception as e:
            return self._json({"ok": False, "error": "No pude guardar: " + str(e)[:160]})


# ---------------------------------------------------------------- arranque
def diagnostico(error=None):
    d = {"generado": datetime.now().isoformat(timespec="seconds"), "solo_lectura": True,
         "carpeta": BASE,
         "credenciales_en": "variables de entorno" if config_en_entorno() else CFG}
    if error:
        d.update(conexion="FALLÓ", detalle=str(error)[:300])
    else:
        d.update(conexion="OK", version_odoo=ODOO.get("version"))
        try:
            whs = almacenes_odoo()
            d["almacenes_encontrados"] = {c: {"nombre_en_odoo": v["nombre_odoo"],
                                              "tiene_ubicacion": bool(v["raiz"])}
                                          for c, v in whs.items()}
            d["almacenes_que_faltan"] = [c for c in ALMACENES if c not in whs]
            d["variantes_totales"] = leer("product.product", "search_count", [])
            muestra = leer("product.product", "search_read",
                           [["default_code", "like", "VIN-"]],
                           fields=["default_code", "display_name",
                                   "product_template_attribute_value_ids"], limit=3)
            d["muestra_vin"] = []
            for p in muestra:
                m, origen = metros_por_pieza(p)
                d["muestra_vin"].append({"sku": p.get("default_code"),
                                         "nombre": p.get("display_name"),
                                         "metros_por_pieza": m, "salieron_de": origen})
        except Exception as e:
            d["detalle_extra"] = str(e)[:300]
    with open(os.path.join(BASE, "diagnostico.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    return d


def main():
    print("=" * 62)
    print("  AUDITOR — Central de Auditorías · Control Interno")
    print("  Solo lectura: este programa nunca escribe en Odoo.")
    print("=" * 62)

    if config_en_entorno():
        print("\nCredenciales: variables de entorno (" + ", ".join(VARS_ODOO) + ")")
    elif not os.path.exists(CFG):
        print("\nNo encontré el archivo de credenciales.")
        print("Lo busqué aquí: " + CFG)
        print("Debe llamarse " + NOMBRE_CFG + " y estar en una carpeta junto a AUDITOR,")
        print("por ejemplo API o API ODOO.")
        if EN_NUBE:
            print("En la nube, define las variables " + ", ".join(VARS_ODOO) + ".")
        diagnostico("No se encontró odoo_config_ecommerce.py ni variables de entorno")
        return 1
    else:
        print("\nCredenciales: " + CFG)
    print("Conectando a Odoo...")
    try:
        conectar()
        print("Conectado. Odoo " + str(ODOO["version"]))
    except Exception as e:
        print("No se pudo conectar: " + str(e)[:200])
        print("La central va a abrir igual, pero con los SKU de ejemplo.")
        diagnostico(e)
    else:
        d = diagnostico()
        faltan = d.get("almacenes_que_faltan") or []
        if faltan:
            print("Aviso: no encontré estos almacenes en Odoo: " + ", ".join(faltan))
        print("Almacenes listos: " + ", ".join(d.get("almacenes_encontrados", {}).keys()))

    url_sheets, _ = config_sheets()
    print("Google Sheets: " + ("conectado" if url_sheets else "sin conectar (falta sheets_config.py)"))

    servidor = ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador)
    url = "http://127.0.0.1:" + str(PUERTO) + "/"

    if EN_NUBE:
        print("\n" + "-" * 62)
        print("  Corriendo en la nube, puerto " + str(PUERTO) + ".")
        print("  Código de acceso: " + ("definido" if CODIGO_DE_ACCESO else "SIN CÓDIGO (cualquiera entra)"))
        print("-" * 62 + "\n", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    print("\n" + "-" * 62)
    print("  EN ESTA COMPUTADORA:")
    print("     " + url)
    ips = ips_locales()
    if ips:
        print("\n  DESDE EL CELULAR (mismo WiFi de la empresa):")
        for ip in ips:
            direccion = "http://" + ip + ":" + str(PUERTO) + "/"
            if CODIGO_DE_ACCESO:
                direccion += "?c=" + CODIGO_DE_ACCESO
            print("     " + direccion)
        if CODIGO_DE_ACCESO:
            print("\n  Codigo de acceso: " + CODIGO_DE_ACCESO +
                  "   (se pide una sola vez por telefono)")
    else:
        print("\n  No pude ver la direccion de red de esta computadora.")
    print("-" * 62)
    print("\nDeja esta ventana abierta mientras auditas.")
    print("La primera vez, Windows va a preguntar si permites el paso: dale Permitir.")
    print("Para terminar, cierra esta ventana.\n")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nListo, cerrando.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("Error inesperado: " + repr(e))
        input("\nPresiona Enter para cerrar...")
        sys.exit(1)
