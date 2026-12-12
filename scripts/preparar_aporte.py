import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


ROOT = Path(__file__).resolve().parents[1]
LISTAS = {
    "Colombia": "Colombia",
    "TV en Español": "TV en Español",
    "TV en Francés": "TV en Francés",
    "Películas": "Películas",
}
TIPOS = (
    "Lista fuente (M3U/M3U8/W3U)",
    "Canal o película individual",
)


def parsear_campos(body):
    campos = {}
    secciones = re.finditer(
        r"^###\s+(.+?)\s*\n(.*?)(?=^###\s+|\Z)",
        body,
        re.MULTILINE | re.DOTALL,
    )
    for seccion in secciones:
        valor = seccion.group(2).strip()
        valor = re.sub(r"\n<!--.*?-->\s*$", "", valor, flags=re.DOTALL).strip()
        campos[seccion.group(1).strip()] = valor
    return campos


def valor_campo(campos, etiqueta, requerido=True):
    valor = campos.get(etiqueta, "").strip()
    if requerido and (not valor or valor.startswith("<!--")):
        raise ValueError(f"Falta completar el campo «{etiqueta}».")
    return valor


def validar_url(url, requerido=True):
    if not url and not requerido:
        return ""
    if len(url) > 2048 or any(caracter.isspace() for caracter in url):
        raise ValueError("La URL está vacía o tiene un formato no válido.")
    partes = urlsplit(url)
    if partes.scheme.lower() not in ("http", "https") or not partes.hostname:
        raise ValueError("La URL debe ser pública y comenzar por http:// o https://.")
    if partes.username or partes.password:
        raise ValueError("No se permiten URLs con credenciales.")
    return url


def url_normalizada(url):
    partes = urlsplit(re.sub(r"\s+", "", url).rstrip("/"))
    return urlunsplit((
        partes.scheme.lower(),
        partes.netloc.lower(),
        partes.path,
        partes.query,
        "",
    ))


def limpiar_texto(valor):
    return " ".join(valor.replace('"', "").split())


def urls_en_archivo(contenido):
    for linea in contenido.splitlines():
        linea = linea.strip()
        if linea.startswith(("http://", "https://")):
            yield linea


def preparar_aporte(evento):
    issue = evento.get("issue") or {}
    campos = parsear_campos(issue.get("body") or "")
    lista = valor_campo(campos, "¿A qué lista quieres aportar?")
    tipo = valor_campo(campos, "¿Qué quieres aportar?")
    url = validar_url(valor_campo(campos, "URL pública"))
    nombre = valor_campo(campos, "Nombre del canal o película")
    grupo = valor_campo(campos, "Categoría o grupo (opcional)", requerido=False)
    logo = validar_url(
        valor_campo(campos, "URL del logo o póster (opcional)", requerido=False),
        requerido=False,
    )
    confirmacion = valor_campo(
        campos,
        "Uso responsable",
    )

    if confirmacion.casefold() != "- [x] confirmo que el enlace es público y que puedo recomendarlo para revisión.".casefold():
        raise ValueError("Debes confirmar el uso responsable del enlace.")
    if lista not in LISTAS:
        raise ValueError("La lista seleccionada no está disponible.")
    if tipo not in TIPOS:
        raise ValueError("El tipo de aporte seleccionado no está disponible.")
    if (
        tipo == "Lista fuente (M3U/M3U8/W3U)"
        and lista != "Películas"
        and urlsplit(url).path.lower().endswith(".w3u")
    ):
        raise ValueError("Las fuentes Wiseplay W3U solo se admiten en Películas.")

    if tipo == "Canal o película individual":
        if not nombre or nombre.lower() == "no aplica":
            raise ValueError("Indica el nombre del canal o la película.")
        if any(caracter in nombre for caracter in "\r\n"):
            raise ValueError("El nombre debe ocupar una sola línea.")

    carpeta = ROOT / "Fuentes" / LISTAS[lista]
    numero_issue = issue.get("number")
    if not isinstance(numero_issue, int):
        raise ValueError("No se pudo identificar la sugerencia.")
    archivo = carpeta / f"aporte-{numero_issue}.txt"
    url_canonica = url_normalizada(url)
    archivos_existentes = [
        carpeta / nombre_archivo
        for nombre_archivo in ("links.txt", "canales.txt")
    ]
    archivos_existentes.extend(sorted(carpeta.glob("aporte-*.txt")))
    for existente in archivos_existentes:
        if not existente.is_file():
            continue
        contenido_existente = existente.read_text(encoding="utf-8")
        if any(
            url_normalizada(url_existente) == url_canonica
            for url_existente in urls_en_archivo(contenido_existente)
        ):
            return {
                "outcome": "duplicate",
                "target_file": existente.relative_to(ROOT).as_posix(),
            }

    if tipo == "Lista fuente (M3U/M3U8/W3U)":
        entrada = url
    else:
        grupo = limpiar_texto(grupo) or ("Películas" if lista == "Películas" else "General")
        nombre = limpiar_texto(nombre)
        atributos = []
        if logo:
            atributos.append(f'tvg-logo="{logo}"')
        atributos.append(f'group-title="{grupo}"')
        entrada = f"#EXTINF:-1 {' '.join(atributos)},{nombre}\n{url}"

    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(f"{entrada}\n", encoding="utf-8")
    return {
        "outcome": "ready",
        "target_file": archivo.relative_to(ROOT).as_posix(),
    }


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Uso: preparar_aporte.py EVENT_JSON GITHUB_OUTPUT")
    import json

    evento = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    resultado = preparar_aporte(evento)
    with Path(sys.argv[2]).open("a", encoding="utf-8") as salida:
        for campo, valor in resultado.items():
            salida.write(f"{campo}={valor}\n")
        salida.write(f"issue_number={evento['issue']['number']}\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"::error::{error}")
        raise SystemExit(1)
