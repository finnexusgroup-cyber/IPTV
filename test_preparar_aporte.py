import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.preparar_aporte as preparar_aporte


def crear_evento(
    issue_number=123,
    lista="Películas",
    tipo="Canal o película individual",
    url="https://media.example/pelicula.mp4",
    nombre="Película de prueba",
    grupo="Drama",
    logo="https://img.example/poster.jpg",
    confirmacion="- [X] Confirmo que el enlace es público y que puedo recomendarlo para revisión.",
):
    campos = [
        ("¿A qué lista quieres aportar?", lista),
        ("¿Qué quieres aportar?", tipo),
        ("URL pública", url),
        ("Nombre del canal o película", nombre),
        ("Categoría o grupo (opcional)", grupo),
        ("URL del logo o póster (opcional)", logo),
        ("Uso responsable", confirmacion),
    ]
    body = "\n\n".join(f"### {etiqueta}\n\n{valor}" for etiqueta, valor in campos)
    return {"issue": {"number": issue_number, "body": body}}


class PrepararAporteTests(unittest.TestCase):
    def test_creates_m3u_entry_in_selected_movies_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(preparar_aporte, "ROOT", Path(tmp)):
                resultado = preparar_aporte.preparar_aporte(crear_evento())

            archivo = Path(tmp) / "Fuentes" / "Películas" / "aporte-123.txt"
            contenido = archivo.read_text(encoding="utf-8")

        self.assertEqual(resultado["outcome"], "ready")
        self.assertEqual(resultado["target_file"], "Fuentes/Películas/aporte-123.txt")
        self.assertIn(
            '#EXTINF:-1 tvg-logo="https://img.example/poster.jpg" group-title="Drama",Película de prueba',
            contenido,
        )
        self.assertTrue(contenido.endswith("https://media.example/pelicula.mp4\n"))

    def test_adds_source_playlist_url_to_selected_list_folder(self):
        evento = crear_evento(
            lista="TV en Español",
            tipo="Lista fuente (M3U/M3U8/W3U)",
            url="https://lists.example/tv.m3u",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(preparar_aporte, "ROOT", Path(tmp)):
                resultado = preparar_aporte.preparar_aporte(evento)

            archivo = Path(tmp) / "Fuentes" / "TV en Español" / "aporte-123.txt"
            contenido = archivo.read_text(encoding="utf-8")

        self.assertEqual(resultado["target_file"], "Fuentes/TV en Español/aporte-123.txt")
        self.assertEqual(contenido, "https://lists.example/tv.m3u\n")

    def test_allows_wiseplay_sources_for_movies(self):
        evento = crear_evento(
            tipo="Lista fuente (M3U/M3U8/W3U)",
            url="https://lists.example/movies.w3u",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(preparar_aporte, "ROOT", Path(tmp)):
                resultado = preparar_aporte.preparar_aporte(evento)

            archivo = Path(tmp) / "Fuentes" / "Películas" / "aporte-123.txt"
            contenido = archivo.read_text(encoding="utf-8")

        self.assertEqual(resultado["outcome"], "ready")
        self.assertEqual(contenido, "https://lists.example/movies.w3u\n")

    def test_creates_a_unique_file_for_each_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(preparar_aporte, "ROOT", Path(tmp)):
                primero = preparar_aporte.preparar_aporte(crear_evento())
                segundo = preparar_aporte.preparar_aporte(
                    crear_evento(
                        issue_number=124,
                        url="https://media.example/otra.mp4",
                        nombre="Otra película",
                    )
                )

        self.assertEqual(primero["target_file"], "Fuentes/Películas/aporte-123.txt")
        self.assertEqual(segundo["target_file"], "Fuentes/Películas/aporte-124.txt")

    def test_detects_duplicate_url_before_appending(self):
        with tempfile.TemporaryDirectory() as tmp:
            fuente_existente = Path(tmp) / "Fuentes" / "Películas" / "canales.txt"
            fuente_existente.parent.mkdir(parents=True)
            fuente_existente.write_text(
                "#EXTINF:-1 group-title=\"Drama\",Película anterior\n"
                "https://media.example/pelicula.mp4/\n",
                encoding="utf-8",
            )
            with patch.object(preparar_aporte, "ROOT", Path(tmp)):
                resultado = preparar_aporte.preparar_aporte(crear_evento())

        self.assertEqual(resultado["outcome"], "duplicate")
        self.assertEqual(
            resultado["target_file"],
            "Fuentes/Películas/canales.txt",
        )

    def test_rejects_non_http_urls_and_unconfirmed_contributions(self):
        invalidos = [
            crear_evento(url="javascript:alert(1)"),
            crear_evento(confirmacion=""),
            crear_evento(
                lista="TV en Español",
                tipo="Lista fuente (M3U/M3U8/W3U)",
                url="https://lists.example/tv.w3u",
            ),
        ]
        for evento in invalidos:
            with self.subTest(evento=evento):
                with tempfile.TemporaryDirectory() as tmp:
                    with patch.object(preparar_aporte, "ROOT", Path(tmp)):
                        with self.assertRaises(ValueError):
                            preparar_aporte.preparar_aporte(evento)


if __name__ == "__main__":
    unittest.main()
