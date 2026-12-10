import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DIR_DOCS = "docs"
DIR_DATA = os.path.join(DIR_DOCS, "data")
os.makedirs(DIR_DATA, exist_ok=True)

HILOS = 30
TIMEOUT = (4, 5)  # 4s conexión, 5s lectura
TZ_CO = timezone(timedelta(hours=-5))


def ahora_colombia():
    return datetime.now(TZ_CO).strftime("%d/%m/%Y %H:%M")


def leer_json(ruta, defecto):
    if not os.path.exists(ruta):
        return defecto
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto


def guardar_json(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def obtener_contenido_fuente(cfg):
    if cfg.get("archivo") and os.path.exists(cfg["archivo"]):
        with open(cfg["archivo"], "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    url = cfg.get("url", "").strip()
    if not url:
        raise ValueError("La lista no tiene 'url' ni 'archivo' configurado.")
    resp = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=20,
        verify=False,
    )
    resp.raise_for_status()
    return resp.text


def parsear_m3u(texto):
    entradas = []
    extinf_actual = None
    ua_actual = "VLC/3.0.20"

    for raw in texto.splitlines():
        linea = raw.strip()
        if not linea or linea == "#EXTM3U":
            continue
        if linea.startswith("#EXTINF:"):
            extinf_actual = linea
            m_ua = re.search(r'http-user-agent="([^"]+)"', linea, re.I)
            ua_actual = m_ua.group(1) if m_ua else "VLC/3.0.20"
        elif linea.startswith("#EXTVLCOPT:http-user-agent="):
            ua_actual = linea.split("=", 1)[1].strip()
        elif not linea.startswith("#") and extinf_actual:
            nombre = extinf_actual.split(",")[-1].strip() or "Canal"
            m_grp = re.search(r'group-title="([^"]*)"', extinf_actual, re.I)
            grupo = m_grp.group(1).strip() if m_grp and m_grp.group(1).strip() else "Sin grupo"
            entradas.append({
                "extinf": extinf_actual,
                "nombre": nombre,
                "grupo": grupo,
                "url": linea,
                "ua": ua_actual,
            })
            extinf_actual = None
    return entradas


def es_stream_continuo(url):
    u = url.lower()
    if ".m3u8" in u or ".m3u" in u:
        return False
    return u.endswith((".ts", ".mp4", ".mp3")) or "/udp/" in u


def probar_canal(item):
    url = item["url"]
    if not re.match(r"^https?://", url, re.I):
        return {**item, "ok": False, "motivo": "URL inválida"}

    try:
        r = requests.get(
            url,
            headers={"User-Agent": item.get("ua") or "VLC/3.0.20"},
            stream=True,
            timeout=TIMEOUT,
            allow_redirects=True,
            verify=False,
        )
        code = r.status_code
        if code != 200:
            r.close()
            return {**item, "ok": False, "motivo": f"HTTP {code}"}

        primeros = b""
        for chunk in r.iter_content(chunk_size=256):
            if chunk:
                primeros = chunk
                break
        r.close()

        if not primeros:
            return {**item, "ok": False, "motivo": "Respuesta vacía"}

        muestra = primeros.decode("utf-8", errors="ignore").strip().lower()
        if "<html" in muestra or "<!doctype" in muestra:
            return {**item, "ok": False, "motivo": "Bloqueado (HTML)"}

        tipo = "Stream" if es_stream_continuo(url) else "HLS"
        return {**item, "ok": True, "motivo": f"HTTP 200 ({tipo})"}

    except requests.exceptions.ConnectTimeout:
        return {**item, "ok": False, "motivo": "Timeout de conexión"}
    except requests.exceptions.ReadTimeout:
        return {**item, "ok": False, "motivo": "Timeout de lectura"}
    except requests.exceptions.ConnectionError as e:
        msg = str(e).lower()
        if "nameresolutionerror" in msg or "failed to resolve" in msg:
            return {**item, "ok": False, "motivo": "Dominio caído (DNS)"}
        return {**item, "ok": False, "motivo": "Error de conexión"}
    except Exception as e:
        return {**item, "ok": False, "motivo": type(e).__name__}


def calcular_estadisticas(activos, eliminados):
    https = http = hls = continuo = geo = not247 = 0
    mapa_grupos = {}
    mapa_errores = {}

    for a in activos:
        u = a["url"].lower()
        if u.startswith("https://"):
            https += 1
        else:
            http += 1
        if es_stream_continuo(u):
            continuo += 1
        else:
            hls += 1

        txt = f"{a['nombre']} {a.get('extinf', '')}".lower()
        if "geo-blocked" in txt:
            geo += 1
        if "not 24/7" in txt:
            not247 += 1

        g = a.get("grupo") or "Sin grupo"
        mapa_grupos[g] = mapa_grupos.get(g, 0) + 1

    for e in eliminados:
        m = e.get("motivo") or "Desconocido"
        if "403" in m or "HTML" in m:
            cat = "Bloqueado / 403 / HTML"
        elif "404" in m:
            cat = "No encontrado (404)"
        elif re.search(r"HTTP 5\d\d", m):
            cat = "Error de servidor (5xx)"
        elif "DNS" in m:
            cat = "Dominio caído (DNS)"
        elif "Timeout" in m:
            cat = "Timeout / Sin respuesta"
        elif "Eliminado de la fuente" in m:
            cat = "Quitado de la fuente"
        else:
            cat = m
        mapa_errores[cat] = mapa_errores.get(cat, 0) + 1

    top_grupos = [
        {"nombre": k, "total": v}
        for k, v in sorted(mapa_grupos.items(), key=lambda x: x[1], reverse=True)[:8]
    ]
    errores = [
        {"tipo": k, "total": v}
        for k, v in sorted(mapa_errores.items(), key=lambda x: x[1], reverse=True)[:6]
    ]

    return {
        "https": https,
        "http": http,
        "hls": hls,
        "continuo": continuo,
        "geoBlocked": geo,
        "not247": not247,
        "topGrupos": top_grupos,
        "errores": errores,
    }


def main():
    listas_cfg = leer_json("listas.json", [])
    resumen_previo = leer_json(os.path.join(DIR_DATA, "resumen.json"), {"listas": [], "historial": []})
    historial = resumen_previo.get("historial", [])
    resumen_listas = []
    tipo_ejecucion = os.environ.get("TIPO_EJECUCION", "Automático semanal")

    for cfg in listas_cfg:
        id_lista = cfg["id"]
        nombre = cfg["nombre"]
        print(f"\n=== Procesando: {nombre} ({id_lista}) ===")

        try:
            texto = obtener_contenido_fuente(cfg)
            canales = parsear_m3u(texto)
        except Exception as err:
            print(f"Error al obtener {nombre}: {err}")
            prev = next((l for l in resumen_previo.get("listas", []) if l["id"] == id_lista), None)
            if prev:
                resumen_listas.append(prev)
            continue

        print(f"Validando {len(canales)} canales en paralelo...")
        resultados = [None] * len(canales)
        with ThreadPoolExecutor(max_workers=HILOS) as pool:
            futuros = {pool.submit(probar_canal, c): i for i, c in enumerate(canales)}
            for fut in as_completed(futuros):
                resultados[futuros[fut]] = fut.result()

        ruta_previos = os.path.join(DIR_DATA, f"previos_{id_lista}.json")
        previos = leer_json(ruta_previos, {})
        urls_entrantes = {r["url"] for r in resultados}

        activos, agregados, recuperados, eliminados = [], [], [], []
        nuevo_mapa_previos = {}
        lineas_m3u = ["#EXTM3U\n"]

        for r in resultados:
            url = r["url"]
            era_previo = url in previos
            estaba_activo = era_previo and previos[url].get("activo") is True

            reg = {
                "nombre": r["nombre"],
                "grupo": r["grupo"],
                "url": url,
                "motivo": r["motivo"],
            }

            if r["ok"]:
                activos.append({**reg, "extinf": r["extinf"]})
                lineas_m3u.append(f"{r['extinf']}\n{url}\n")
                if not era_previo:
                    agregados.append({**reg, "motivo": "Nuevo canal activo"})
                elif not estaba_activo:
                    recuperados.append({**reg, "motivo": "Volvió a responder"})
                nuevo_mapa_previos[url] = {"activo": True, "nombre": r["nombre"], "grupo": r["grupo"]}
            else:
                motivo_final = f"Dejó de funcionar ({r['motivo']})" if estaba_activo else r["motivo"]
                eliminados.append({**reg, "motivo": motivo_final})
                nuevo_mapa_previos[url] = {"activo": False, "nombre": r["nombre"], "grupo": r["grupo"]}

        for url_prev, info_prev in previos.items():
            if url_prev not in urls_entrantes:
                eliminados.append({
                    "nombre": info_prev.get("nombre", "Canal anterior"),
                    "grupo": info_prev.get("grupo", "Previo"),
                    "url": url_prev,
                    "motivo": "Eliminado de la fuente",
                })

        # Guardar archivo .m3u limpio en docs/<id>.m3u
        with open(os.path.join(DIR_DOCS, f"{id_lista}.m3u"), "w", encoding="utf-8") as f:
            f.write("\n".join(lineas_m3u))

        # Guardar detalle y estado previo
        guardar_json(ruta_previos, nuevo_mapa_previos)
        guardar_json(os.path.join(DIR_DATA, f"detalle_{id_lista}.json"), {
            "activos": [{k: v for k, v in a.items() if k != "extinf"} for a in activos],
            "agregados": agregados,
            "recuperados": recuperados,
            "eliminados": eliminados,
        })

        conteos = {
            "total": len(resultados),
            "activos": len(activos),
            "agregados": len(agregados),
            "recuperados": len(recuperados),
            "eliminados": len(eliminados),
        }
        fecha = ahora_colombia()
        stats = calcular_estadisticas(activos, eliminados)

        resumen_listas.append({
            "id": id_lista,
            "nombre": nombre,
            "fuente": cfg.get("url") or cfg.get("archivo"),
            "archivoM3U": f"{id_lista}.m3u",
            "actualizadoEn": fecha,
            "conteos": conteos,
            "stats": stats,
        })

        historial.insert(0, {
            "idLista": id_lista,
            "nombreLista": nombre,
            "tipoEjecucion": tipo_ejecucion,
            "fecha": fecha,
            "conteos": conteos,
        })

        print(f"Listo {nombre}: {len(activos)} activos | {len(eliminados)} caídos")

    guardar_json(os.path.join(DIR_DATA, "resumen.json"), {
        "ultimaActualizacion": ahora_colombia(),
        "listas": resumen_listas,
        "historial": historial[:40],
    })


if __name__ == "__main__":
    main()
      
