import os
import re
import json
import unicodedata
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import unquote, urlparse
import requests

FUENTES_DIR = "Fuentes"
DOCS_DIR = "docs"
DATA_DIR = os.path.join(DOCS_DIR, "data")
TIMEOUT = 10
MAX_WORKERS = 35
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) IPTV-Validator/2.0"}


def slugify(texto):
    norm = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode("utf-8")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    return slug or "lista"


def ahora_colombia():
    tz = timezone(timedelta(hours=-5))
    return datetime.now(tz).strftime("%d/%m/%Y %H:%M")


def parsear_extinf(linea_extinf, url, nombre_lista, fuente):
    grupo_m = re.search(r'group-title="([^"]*)"', linea_extinf, re.IGNORECASE)
    grupo = grupo_m.group(1).strip() if grupo_m and grupo_m.group(1).strip() else "General"
    nombre = linea_extinf.split(",")[-1].strip() if "," in linea_extinf else "Canal sin nombre"
    return {
        "nombre": nombre or "Canal sin nombre",
        "grupo": grupo,
        "extinf": linea_extinf.strip(),
        "url": url.strip(),
        "lista": nombre_lista,
        "fuente_id": fuente,
    }


def extraer_canales_de_texto(contenido, nombre_lista, permitir_sublistas=True, fuente=None):
    canales = []
    lineas = [l.strip() for l in contenido.splitlines() if l.strip()]
    extinf_actual = None

    for linea in lineas:
        if linea.startswith("#EXTM3U"):
            continue
        if linea.startswith("#EXTINF"):
            extinf_actual = linea
            continue
        if linea.startswith("#"):
            continue

        if linea.startswith(("http://", "https://")):
            if extinf_actual:
                canales.append(parsear_extinf(extinf_actual, linea, nombre_lista, fuente))
                extinf_actual = None
            elif permitir_sublistas:
                sub = descargar_y_extraer(linea, nombre_lista)
                if sub:
                    canales.extend(sub)
                else:
                    canales.append({
                        "nombre": linea.split("/")[-1][:45] or "Stream directo",
                        "grupo": "General",
                        "extinf": f'#EXTINF:-1 group-title="General",{linea.split("/")[-1][:45] or "Stream"}',
                        "url": linea,
                        "lista": nombre_lista,
                        "fuente_id": linea,
                    })
            else:
                canales.append({
                    "nombre": linea.split("/")[-1][:45] or "Stream directo",
                    "grupo": "General",
                    "extinf": f'#EXTINF:-1 group-title="General",{linea.split("/")[-1][:45] or "Stream"}',
                    "url": linea,
                    "lista": nombre_lista,
                    "fuente_id": fuente,
                })
        else:
            extinf_actual = None

    return canales


def descargar_y_extraer(url, nombre_lista):
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code == 200 and ("#EXTM3U" in r.text[:300] or "#EXTINF" in r.text[:1000]):
            return extraer_canales_de_texto(r.text, nombre_lista, permitir_sublistas=False, fuente=url)
    except Exception:
        pass
    return []


def describir_fuente(fuente_id):
    parsed = urlparse(fuente_id)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        nombre = unquote(os.path.basename(parsed.path.rstrip("/"))) or parsed.netloc
        return {
            "id": fuente_id,
            "nombre": nombre,
            "url": fuente_id,
            "host": parsed.netloc,
            "total": 0,
            "unicos": 0,
            "duplicados": 0,
            "activos": 0,
            "caidos": 0,
        }

    return {
        "id": fuente_id,
        "nombre": os.path.basename(fuente_id) or fuente_id,
        "url": "",
        "host": "Archivo local",
        "total": 0,
        "unicos": 0,
        "duplicados": 0,
        "activos": 0,
        "caidos": 0,
    }


def cargar_canales_carpeta(ruta_carpeta, nombre_lista):
    vistos = {}
    fuentes = {}
    for archivo in sorted(os.listdir(ruta_carpeta)):
        if not archivo.lower().endswith((".txt", ".m3u", ".m3u8")):
            continue
        ruta_archivo = os.path.join(ruta_carpeta, archivo)
        if not os.path.isfile(ruta_archivo):
            continue
        with open(ruta_archivo, "r", encoding="utf-8", errors="ignore") as f:
            texto = f.read()
        fuente_archivo = os.path.relpath(ruta_archivo, ruta_carpeta)
        for ch in extraer_canales_de_texto(
            texto, nombre_lista, permitir_sublistas=True, fuente=fuente_archivo
        ):
            clave = ch["url"].strip()
            fuente_id = ch.get("fuente_id") or fuente_archivo
            fuente = fuentes.setdefault(fuente_id, describir_fuente(fuente_id))
            fuente["total"] += 1
            if clave not in vistos:
                vistos[clave] = ch
                fuente["unicos"] += 1
            else:
                fuente["duplicados"] += 1
    return list(vistos.values()), list(fuentes.values())


def registrar_estado_fuente(fuentes, canal, activo):
    fuente = fuentes.get(canal.get("fuente_id"))
    if fuente:
        fuente["activos" if activo else "caidos"] += 1


def clasificar_error(exc_o_status):
    s = str(exc_o_status).lower()
    if "403" in s or "401" in s or "html" in s:
        return "Bloqueado / 403 / HTML"
    if "404" in s or "410" in s:
        return "No encontrado (404)"
    if "timeout" in s or "timed out" in s:
        return "Tiempo agotado (Timeout)"
    if "ssl" in s or "certificate" in s:
        return "Error SSL / Certificado"
    if "name or service not known" in s or "nodename" in s or "dns" in s:
        return "Dominio caído / DNS"
    if isinstance(exc_o_status, int):
        return f"Error conexión ({exc_o_status})"
    if "connection refused" in s or "111" in s:
        return "Conexión rechazada (Servidor apagado)"
    if "no address associated with hostname" in s or "nameresolutionerror" in s:
        return "Dominio caído / DNS"
    if "remotedisconnected" in s or "connection aborted" in s:
        return "Conexión interrumpida por el servidor"
    return "Error de conexión genérico"


def verificar_canal(canal):
    url = canal["url"]
    try:
        with requests.get(url, headers=HEADERS, timeout=TIMEOUT, stream=True, allow_redirects=True) as r:
            if r.status_code >= 400:
                return False, clasificar_error(r.status_code)
            ctype = (r.headers.get("Content-Type") or "").lower()
            primer_bloque = b""
            for chunk in r.iter_content(chunk_size=512):
                if chunk:
                    primer_bloque = chunk
                    break
            if "text/html" in ctype and b"#EXTM3U" not in primer_bloque:
                return False, "Bloqueado / 403 / HTML"
            if not primer_bloque:
                return False, "Stream vacío"
            return True, f"HTTP {r.status_code} OK"
    except Exception as e:
        return False, clasificar_error(e)


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.isdir(FUENTES_DIR):
        print(f"No existe la carpeta '{FUENTES_DIR}/'.")
        return

    carpetas = sorted([
        d for d in os.listdir(FUENTES_DIR)
        if os.path.isdir(os.path.join(FUENTES_DIR, d)) and not d.startswith(".")
    ])

    resumen_path = os.path.join(DATA_DIR, "resumen.json")
    historial_previo = []
    if os.path.exists(resumen_path):
        try:
            with open(resumen_path, "r", encoding="utf-8") as f:
                historial_previo = json.load(f).get("historial", [])
        except Exception:
            historial_previo = []

    listas_resumen = []
    nuevos_eventos = []
    fecha_global = ahora_colombia()
    tipo_ejecucion = os.environ.get("TIPO_EJECUCION", "Automática")

    for nombre_lista in carpetas:
        list_id = slugify(nombre_lista)
        ruta_carpeta = os.path.join(FUENTES_DIR, nombre_lista)
        print(f"\n=== Procesando: {nombre_lista} ({list_id}) ===")

        canales, fuentes = cargar_canales_carpeta(ruta_carpeta, nombre_lista)
        fuentes_por_id = {fuente["id"]: fuente for fuente in fuentes}
        print(f"Validando {len(canales)} canales en paralelo...")

        previos_path = os.path.join(DATA_DIR, f"previos_{list_id}.json")
        previos = {}
        if os.path.exists(previos_path):
            try:
                with open(previos_path, "r", encoding="utf-8") as f:
                    previos = json.load(f)
            except Exception:
                previos = {}

        activos, agregados, recuperados, eliminados = [], [], [], []
        errores_count = {}
        grupos_count = {}
        https_c = http_c = hls_c = cont_c = geo_c = not247_c = 0
        nuevo_estado_previos = {}

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futuros = {executor.submit(verificar_canal, ch): ch for ch in canales}
            for fut in as_completed(futuros):
                ch = futuros[fut]
                ok, motivo = fut.result()
                url = ch["url"]
                prev_info = previos.get(url)
                registrar_estado_fuente(fuentes_por_id, ch, ok)

                if ok:
                    item = {
                        "nombre": ch["nombre"],
                        "grupo": ch["grupo"],
                        "url": url,
                        "motivo": motivo,
                        "extinf": ch["extinf"],
                    }
                    activos.append(item)
                    nuevo_estado_previos[url] = {"activo": True, "nombre": ch["nombre"], "grupo": ch["grupo"]}

                    if prev_info is None:
                        agregados.append({**item, "motivo": "Nuevo canal"})
                    elif not prev_info.get("activo", True):
                        recuperados.append({**item, "motivo": "Recuperado"})

                    if url.lower().startswith("https://"):
                        https_c += 1
                    else:
                        http_c += 1
                    if ".m3u8" in url.lower():
                        hls_c += 1
                    else:
                        cont_c += 1
                    if "geo-blocked" in ch["nombre"].lower():
                        geo_c += 1
                    if "not 24/7" in ch["nombre"].lower():
                        not247_c += 1
                    grupos_count[ch["grupo"]] = grupos_count.get(ch["grupo"], 0) + 1
                else:
                    eliminados.append({
                        "nombre": ch["nombre"],
                        "grupo": ch["grupo"],
                        "url": url,
                        "motivo": motivo,
                    })
                    nuevo_estado_previos[url] = {"activo": False, "nombre": ch["nombre"], "grupo": ch["grupo"]}
                    errores_count[motivo] = errores_count.get(motivo, 0) + 1

        activos.sort(key=lambda x: (x["grupo"].lower(), x["nombre"].lower()))
        eliminados.sort(key=lambda x: x["nombre"].lower())

        archivo_m3u = f"{list_id}.m3u"
        with open(os.path.join(DOCS_DIR, archivo_m3u), "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for ch in activos:
                f.write(f"{ch['extinf']}\n{ch['url']}\n")

        with open(os.path.join(DATA_DIR, f"detalle_{list_id}.json"), "w", encoding="utf-8") as f:
            json.dump({
                "activos": activos,
                "agregados": agregados,
                "recuperados": recuperados,
                "eliminados": eliminados,
            }, f, ensure_ascii=False, indent=2)

        with open(previos_path, "w", encoding="utf-8") as f:
            json.dump(nuevo_estado_previos, f, ensure_ascii=False)

        conteos = {
            "total": len(canales),
            "activos": len(activos),
            "agregados": len(agregados),
            "recuperados": len(recuperados),
            "eliminados": len(eliminados),
        }
        actualizado_en = ahora_colombia()
        top_grupos = [{"nombre": k, "total": v} for k, v in sorted(grupos_count.items(), key=lambda x: -x[1])[:12]]
        errores_lista = [{"tipo": k, "total": v} for k, v in sorted(errores_count.items(), key=lambda x: -x[1])]

        listas_resumen.append({
            "id": list_id,
            "nombre": nombre_lista,
            "fuente": ruta_carpeta,
            "archivoM3U": archivo_m3u,
            "actualizadoEn": actualizado_en,
            "conteos": conteos,
            "fuentes": fuentes,
            "stats": {
                "https": https_c,
                "http": http_c,
                "hls": hls_c,
                "continuo": cont_c,
                "geoBlocked": geo_c,
                "not247": not247_c,
                "topGrupos": top_grupos,
                "errores": errores_lista,
            },
        })

        nuevos_eventos.append({
            "nombreLista": nombre_lista,
            "fecha": actualizado_en,
            "tipoEjecucion": tipo_ejecucion,
            "conteos": conteos,
        })
        print(f"Listo {nombre_lista}: {len(activos)} activos | {len(eliminados)} caídos")

    historial_final = (nuevos_eventos + historial_previo)[:30]
    with open(resumen_path, "w", encoding="utf-8") as f:
        json.dump({
            "ultimaActualizacion": fecha_global,
            "listas": listas_resumen,
            "historial": historial_final,
        }, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
