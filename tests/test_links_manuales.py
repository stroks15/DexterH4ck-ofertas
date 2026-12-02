import os
import tempfile
import unittest
from unittest.mock import patch

import monitor_ofertas as mon


class LinksManualesTests(unittest.TestCase):
    def test_archivo_vacio_no_cambia_nada(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "links_manuales.txt")
            open(ruta, "w", encoding="utf-8").write("# solo comentarios\n\n")
            self.assertEqual(mon.leer_links_manuales(ruta), [])
            self.assertEqual(mon.cargar_candidatos_manuales(ruta), [])

    def test_archivo_inexistente_devuelve_vacio(self):
        self.assertEqual(mon.leer_links_manuales("/no/existe/links.txt"), [])
        self.assertEqual(mon.cargar_candidatos_manuales("/no/existe/links.txt"), [])

    def test_lee_una_url_por_linea_ignorando_comentarios(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "links_manuales.txt")
            open(ruta, "w", encoding="utf-8").write(
                "# comentario\nhttps://www.mercadolibre.com.mx/clips/?item_id=MLM1\n\n"
                "https://articulo.mercadolibre.com.mx/MLM-2-x\n"
            )
            self.assertEqual(mon.leer_links_manuales(ruta), [
                "https://www.mercadolibre.com.mx/clips/?item_id=MLM1",
                "https://articulo.mercadolibre.com.mx/MLM-2-x",
            ])

    def test_resuelve_links_y_descarta_los_sin_resolver(self):
        candidato = {"tienda": "Mercado Libre MX", "titulo": "Producto", "item_id": "MLM1",
                     "url": "https://articulo.mercadolibre.com.mx/MLM-1-x", "precio_actual": 100}
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "links_manuales.txt")
            open(ruta, "w", encoding="utf-8").write(
                "https://www.mercadolibre.com.mx/clips/?item_id=MLM1\nhttps://ejemplo.test/sin-id\n"
            )
            with patch("scrapers.mercado_libre_api.resolver_link_clips",
                       side_effect=lambda url: candidato if "MLM1" in url else None):
                self.assertEqual(mon.cargar_candidatos_manuales(ruta), [candidato])


if __name__ == "__main__":
    unittest.main()
