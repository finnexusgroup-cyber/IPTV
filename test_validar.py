import json
from http.client import RemoteDisconnected
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import validar


class RespuestaFuente:
    status_code = 200

    def __init__(self, text):
        self.text = text


class RespuestaVideo:
    def __init__(self, status_code):
        self.status_code = status_code
        self.cerrada = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.cerrada = True

    def iter_content(self, *args, **kwargs):
        raise AssertionError("A direct video response must not be read")


class RespuestaStream(RespuestaVideo):
    headers = {"Content-Type": "video/mp2t"}

    def iter_content(self, *args, **kwargs):
        return iter(())


class CargaFuentesTests(unittest.TestCase):
    def test_counts_unique_and_duplicate_channels_per_source(self):
        primera = "https://example.test/primera.m3u"
        segunda = "https://example.test/segunda.m3u"
        playlists = {
            primera: "\n".join([
                "#EXTM3U",
                '#EXTINF:-1 group-title="A",Canal uno',
                "https://stream.test/uno",
                '#EXTINF:-1 group-title="A",Canal dos',
                "https://stream.test/dos",
            ]),
            segunda: "\n".join([
                "#EXTM3U",
                '#EXTINF:-1 group-title="B",Canal dos duplicado',
                "https://stream.test/dos",
                '#EXTINF:-1 group-title="B",Canal tres',
                "https://stream.test/tres",
            ]),
        }

        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp) / "fuente"
            carpeta.mkdir()
            (carpeta / "links.txt").write_text(
                f"{primera}\n{segunda}\n", encoding="utf-8"
            )

            with patch.object(
                validar.requests,
                "get",
                side_effect=lambda url, **kwargs: RespuestaFuente(playlists[url]),
            ):
                canales, fuentes = validar.cargar_canales_carpeta(
                    str(carpeta), "Principal"
                )

        self.assertEqual(len(canales), 3)
        por_id = {fuente["id"]: fuente for fuente in fuentes}
        self.assertEqual(por_id[primera]["unicos"], 2)
        self.assertEqual(por_id[primera]["duplicados"], 0)
        self.assertEqual(por_id[segunda]["unicos"], 1)
        self.assertEqual(por_id[segunda]["duplicados"], 1)
        self.assertEqual(
            {canal["fuente_id"] for canal in canales},
            {primera, segunda},
        )

    def test_counts_active_and_unavailable_channels_per_source(self):
        fuentes = {
            "https://example.test/lista.m3u": {
                "activos": 0,
                "caidos": 0,
            }
        }

        validar.registrar_estado_fuente(
            fuentes,
            {"fuente_id": "https://example.test/lista.m3u"},
            True,
        )
        validar.registrar_estado_fuente(
            fuentes,
            {"fuente_id": "https://example.test/lista.m3u"},
            False,
        )

        self.assertEqual(fuentes["https://example.test/lista.m3u"]["activos"], 1)
        self.assertEqual(fuentes["https://example.test/lista.m3u"]["caidos"], 1)


class ClasificacionErrorTests(unittest.TestCase):
    def test_classifies_connection_errors_without_raw_exception_text(self):
        casos = {
            "HTTPConnectionPool: Connection refused": "Conexión rechazada (Servidor apagado)",
            "HTTPConnectionPool: [Errno 111]": "Conexión rechazada (Servidor apagado)",
            "No address associated with hostname": "Dominio caído / DNS",
            "NameResolutionError: failed to resolve": "Dominio caído / DNS",
            "RemoteDisconnected: remote end closed connection": "Conexión interrumpida por el servidor",
            "Connection aborted.": "Conexión interrumpida por el servidor",
            "Max retries exceeded with unknown cause": "Error de conexión genérico",
        }

        for error, esperado in casos.items():
            with self.subTest(error=error):
                resultado = validar.clasificar_error(error)
                self.assertEqual(resultado, esperado)
                self.assertNotIn("HTTPConnectionPool", resultado)
                self.assertNotIn("Max retries exceeded", resultado)

    def test_preserves_existing_http_error_classification(self):
        casos = {
            400: "Error conexión (400)",
            403: "Bloqueado / 403 / HTML",
            404: "No encontrado (404)",
            500: "Error conexión (500)",
            502: "Error conexión (502)",
            503: "Error conexión (503)",
            504: "Error conexión (504)",
            "Read timed out": "Tiempo agotado (Timeout)",
            "SSL certificate verify failed": "Error SSL / Certificado",
        }

        for error, esperado in casos.items():
            with self.subTest(error=error):
                self.assertEqual(validar.clasificar_error(error), esperado)


class PeliculasTests(unittest.TestCase):
    def test_extracts_m3u_pairs_from_markdown_wrapped_playlist(self):
        contenido = "\n".join([
            "# Playlist de películas",
            "Texto descriptivo que debe ignorarse.",
            "#EXTM3U",
            '#EXTINF:-1 tvg-logo="https://img.test/poster.jpg" group-title="Drama",Pelicula Uno',
            "Texto Markdown ignorado",
            "https://media.test/uno.mp4",
            "[Enlace de descarga](https://media.test/ignorado.mp4)",
        ])

        canales, urls_sueltas = validar.extraer_contenido_peliculas(
            contenido, "Películas", "lista.md"
        )

        self.assertEqual(urls_sueltas, [])
        self.assertEqual(len(canales), 1)
        self.assertEqual(canales[0]["nombre"], "Pelicula Uno")
        self.assertEqual(canales[0]["grupo"], "Drama")
        self.assertIn('tvg-logo="https://img.test/poster.jpg"', canales[0]["extinf"])
        self.assertEqual(canales[0]["url"], "https://media.test/uno.mp4")

    def test_extracts_nested_w3u_groups_and_station_images(self):
        contenido = json.dumps({
            "groups": [{
                "name": "Acción",
                "groups": [{
                    "name": "Clásicos",
                    "stations": [{
                        "name": "Película Dos",
                        "image": "https://img.test/dos.jpg",
                        "url": "https://media.test/dos.mkv",
                    }],
                }],
            }],
        })

        canales, urls_sueltas = validar.extraer_contenido_peliculas(
            contenido, "Películas", "canales.txt"
        )

        self.assertEqual(urls_sueltas, [])
        self.assertEqual(len(canales), 1)
        self.assertEqual(canales[0]["nombre"], "Película Dos")
        self.assertEqual(canales[0]["grupo"], "Clásicos")
        self.assertIn('tvg-logo="https://img.test/dos.jpg"', canales[0]["extinf"])

    def test_loads_extensionless_playlist_urls_and_deduplicates_normalized_urls(self):
        playlist_url = "https://example.test/playlist.md"
        contenido_remoto = "\n".join([
            "# Películas",
            "#EXTINF:-1 group-title=\"Drama\",Uno",
            "https://media.test/uno.mp4",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            (carpeta / "links.txt").write_text(f"{playlist_url}\n", encoding="utf-8")
            (carpeta / "canales.txt").write_text(
                "\n".join([
                    "#EXTINF:-1 group-title=\"Drama\",Uno duplicado",
                    "https://media.test/uno.mp4/ ",
                    "#EXTINF:-1 group-title=\"Comedia\",Dos",
                    "https://media.test/dos.mkv",
                ]),
                encoding="utf-8",
            )
            with patch.object(
                validar.requests, "get", return_value=RespuestaFuente(contenido_remoto)
            ):
                canales, fuentes = validar.cargar_canales_peliculas(
                    str(carpeta), "Películas"
                )

        self.assertEqual(
            {canal["url"] for canal in canales},
            {"https://media.test/uno.mp4", "https://media.test/dos.mkv"},
        )
        self.assertEqual(sum(fuente["duplicados"] for fuente in fuentes), 1)

    def test_direct_video_validation_accepts_200_and_206_without_reading_body(self):
        for status in (200, 206):
            with self.subTest(status=status):
                respuesta = RespuestaVideo(status)
                with patch.object(validar.requests, "get", return_value=respuesta) as get:
                    ok, motivo = validar.verificar_canal(
                        {"url": "https://media.test/video.mp4?token=abc"},
                        es_pelicula=True,
                    )

                self.assertTrue(ok)
                self.assertEqual(motivo, f"HTTP {status} OK")
                self.assertTrue(respuesta.cerrada)
                get.assert_called_once_with(
                    "https://media.test/video.mp4?token=abc",
                    headers=validar.HEADERS,
                    timeout=validar.MOVIE_TIMEOUT,
                    stream=True,
                    allow_redirects=True,
                )

    def test_m3u8_source_is_kept_as_a_stream(self):
        with patch.object(validar.requests, "get") as get:
            canales = validar.cargar_url_pelicula(
                "https://media.test/live.m3u8", "Películas"
            )

        get.assert_not_called()
        self.assertEqual(len(canales), 1)
        self.assertEqual(canales[0]["url"], "https://media.test/live.m3u8")

    def test_reads_generated_contribution_files_for_movies(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            (carpeta / "aporte-123.txt").write_text(
                "#EXTINF:-1 group-title=\"Drama\",Película aportada\n"
                "https://media.test/aportada.mp4\n",
                encoding="utf-8",
            )

            canales, fuentes = validar.cargar_canales_peliculas(
                str(carpeta), "Películas"
            )

        self.assertEqual(len(canales), 1)
        self.assertEqual(canales[0]["nombre"], "Película aportada")
        self.assertEqual(canales[0]["grupo"], "Drama")
        self.assertEqual(fuentes[0]["id"], "aporte-123.txt")

    def test_reads_generated_contribution_files_for_tv_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            (carpeta / "aporte-123.txt").write_text(
                "#EXTINF:-1 group-title=\"Noticias\",Canal aportado\n"
                "https://media.test/canal.m3u8\n",
                encoding="utf-8",
            )

            canales, _ = validar.cargar_canales_carpeta(
                str(carpeta), "TV en Español"
            )

        self.assertEqual(len(canales), 1)
        self.assertEqual(canales[0]["nombre"], "Canal aportado")
        self.assertEqual(canales[0]["url"], "https://media.test/canal.m3u8")

    def test_main_generates_peliculas_runtime_files_and_summary_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fuentes = root / "Fuentes" / "Películas"
            docs = root / "docs"
            data = docs / "data"
            fuentes.mkdir(parents=True)
            data.mkdir(parents=True)
            (fuentes / "links.txt").write_text(
                "https://example.test/movies\n", encoding="utf-8"
            )

            with patch.multiple(
                validar,
                FUENTES_DIR=str(root / "Fuentes"),
                DOCS_DIR=str(docs),
                DATA_DIR=str(data),
            ), patch.object(
                validar.requests,
                "get",
                return_value=RespuestaFuente(
                    '#EXTINF:-1 group-title="Drama",Final\n'
                    "https://media.test/final.mp4"
                ),
            ), patch.object(validar, "verificar_canal", return_value=(True, "HTTP 200 OK")):
                validar.main()

            resumen = json.loads((data / "resumen.json").read_text(encoding="utf-8"))
            detalle = json.loads(
                (data / "detalle_peliculas.json").read_text(encoding="utf-8")
            )
            previos = json.loads(
                (data / "previos_peliculas.json").read_text(encoding="utf-8")
            )
            lista = docs / "peliculas.m3u"
            self.assertTrue(lista.is_file())
            self.assertTrue(lista.read_text(encoding="utf-8").startswith("#EXTM3U\n"))
            self.assertEqual(resumen["listas"][0]["id"], "peliculas")
            self.assertEqual(resumen["listas"][0]["archivoM3U"], "peliculas.m3u")
            self.assertEqual(resumen["listas"][0]["conteos"]["activos"], 1)
            self.assertEqual(len(detalle["activos"]), 1)
            self.assertEqual(len(previos), 1)


class ValidacionFlvTests(unittest.TestCase):
    def test_flv_checks_status_without_reading_stream_and_ignores_query(self):
        respuesta = RespuestaVideo(200)
        url = "https://media.test/canal.FLV?token=secreto"
        with patch.object(validar.requests, "get", return_value=respuesta) as get:
            resultado = validar.verificar_canal({"url": url})

        self.assertEqual(resultado, (True, "HTTP 200 OK"))
        self.assertTrue(respuesta.cerrada)
        get.assert_called_once_with(
            url,
            headers={"User-Agent": "VLC/3.0.20 LibVLC/3.0.20"},
            timeout=9,
            stream=True,
            allow_redirects=True,
        )

    def test_flv_http_404_and_410_are_dead(self):
        for status in (404, 410):
            with self.subTest(status=status):
                with patch.object(validar.requests, "get", return_value=RespuestaVideo(status)):
                    activo, motivo = validar.verificar_canal({
                        "url": f"https://media.test/canal.flv?status={status}"
                    })

                self.assertFalse(activo)
                self.assertEqual(motivo, "No encontrado (404)")

    def test_flv_dns_errors_are_dead_and_abrupt_disconnects_are_active(self):
        casos = [
            (validar.requests.exceptions.ConnectionError(
                "NameResolutionError: host unavailable"
            ), False, "Dominio caído / DNS"),
            (validar.requests.exceptions.ConnectionError(
                "No address associated with hostname"
            ), False, "Dominio caído / DNS"),
            (RemoteDisconnected("remote end closed connection"), True,
             "Conexión interrumpida por el servidor (considerado activo)"),
            (validar.requests.exceptions.ConnectionError("Connection aborted."), True,
             "Conexión interrumpida por el servidor (considerado activo)"),
        ]
        for error, esperado_activo, esperado_motivo in casos:
            with self.subTest(error=str(error)):
                with patch.object(validar.requests, "get", side_effect=error):
                    activo, motivo = validar.verificar_canal({
                        "url": "https://media.test/canal.flv"
                    })

                self.assertEqual(activo, esperado_activo)
                self.assertEqual(motivo, esperado_motivo)

    def test_non_flv_keeps_existing_validation_path(self):
        with patch.object(validar.requests, "get", return_value=RespuestaStream(200)) as get:
            activo, motivo = validar.verificar_canal(
                {"url": "https://media.test/canal.m3u8?format=flv"}
            )

        self.assertFalse(activo)
        self.assertEqual(motivo, "Stream vacío")
        get.assert_called_once_with(
            "https://media.test/canal.m3u8?format=flv",
            headers=validar.HEADERS,
            timeout=validar.TIMEOUT,
            stream=True,
            allow_redirects=True,
        )


if __name__ == "__main__":
    unittest.main()
