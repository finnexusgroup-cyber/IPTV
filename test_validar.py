import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import validar


class RespuestaFuente:
    status_code = 200

    def __init__(self, text):
        self.text = text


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


if __name__ == "__main__":
    unittest.main()
