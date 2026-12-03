"""Canales de Telegram con solo %: el % declarado es el único requisito.

En grupos como Ofertas Imperdibles, Ofertas Premium MX, Ofertas de Yanni o
LiquidaZona Oficial las publicaciones no traen precio anterior y a veces ni
precio actual: solo el porcentaje. Esas publicaciones se descartaban en
ambos caminos de ingesta de Telegram (scrapers/telegram_ofertas.py y
scrapers/telegram_monitor_scraper.py) y en procesar_candidatos (sin_precio).
También se verifica que la foto de la publicación viaje en el candidato, que
antes nunca se extraía y por eso las alertas de Telegram salían sin foto.
"""
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup

import monitor_ofertas
from monitor_ofertas import procesar_candidatos
from scrapers.telegram_monitor_scraper import (
    _armar,
    candidatos_de_mensaje,
    parsear_vista_publica,
)
from scrapers.telegram_ofertas import _candidate, _foto_publicacion
from tools.telegram_bot import format_alert

URL = "https://www.walmart.com.mx/ip/pantalla-samsung-55/123456789"
TEXTO_SOLO_PORCENTAJE = (
    "🔥 Pantalla Samsung 55 pulgadas 4K\n"
    "70% DE DESCUENTO\n"
    f"🔗 {URL}"
)
TEXTO_SIN_PRECIO_NI_PORCENTAJE = (
    "🔥 Pantalla Samsung 55 pulgadas 4K\n"
    f"🔗 {URL}"
)


class CandidateSinPrecioTests(unittest.TestCase):
    def test_solo_porcentaje_conserva_candidato(self):
        item = _candidate("Ofertas Premium MX", TEXTO_SOLO_PORCENTAJE)
        self.assertIsNotNone(item)
        self.assertEqual(item["descuento_declarado"], 70)
        self.assertIsNone(item["precio_actual"])
        self.assertEqual(item["url"], URL)

    def test_sin_precio_ni_porcentaje_se_descarta(self):
        self.assertIsNone(_candidate("Ofertas Premium MX", TEXTO_SIN_PRECIO_NI_PORCENTAJE))

    def test_armar_solo_porcentaje(self):
        item = _armar("Pantalla Samsung 55 pulgadas 4K\n70% DE DESCUENTO", URL,
                      "Walmart MX", "Ofertas Premium MX", 5, (), None)
        self.assertIsNotNone(item)
        self.assertEqual(item["descuento"], 70)
        self.assertEqual(item["precio_actual"], 0.0)

    def test_armar_sin_precio_ni_porcentaje(self):
        self.assertIsNone(_armar("Pantalla Samsung 55 pulgadas 4K", URL,
                                 "Walmart MX", "Ofertas Premium MX", 5, (), None))


class FotoPublicacionTests(unittest.TestCase):
    HTML = """
    <div class="tgme_widget_message">
      <a class="tgme_widget_message_photo_wrap"
         style="background-image:url('https://cdn4.cdn-telegram.org/file/abc123.jpg')"></a>
      <div class="tgme_widget_message_text">Pantalla Samsung 55 pulgadas 4K
      70% DE DESCUENTO
      <a href="https://www.walmart.com.mx/ip/pantalla-samsung-55/123456789">Ver oferta</a></div>
    </div>
    """

    def test_foto_publicacion_extrae_url(self):
        post = BeautifulSoup(self.HTML, "html.parser").select_one(".tgme_widget_message")
        self.assertEqual(
            _foto_publicacion(post),
            "https://cdn4.cdn-telegram.org/file/abc123.jpg",
        )

    def test_parsear_vista_publica_lleva_foto(self):
        items, visibles = parsear_vista_publica(self.HTML, "Ofertas Premium MX", 5)
        self.assertEqual(visibles, 1)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["imagen"], "https://cdn4.cdn-telegram.org/file/abc123.jpg")
        self.assertEqual(items[0]["descuento"], 70)


class PublicarSoloPorcentajeTests(unittest.TestCase):
    def test_telegram_sin_precio_con_70_porciento_se_publica(self):
        item = {
            "tienda": "Walmart MX",
            "titulo": "Pantalla Samsung 55 pulgadas 4K",
            "url": URL,
            "precio_actual": None,
            "precio_anterior": None,
            "descuento": 70,
            "descuento_declarado": 70,
            "origen": "Ofertas Premium MX",
            "origen_link": "Telegram",
        }
        with patch.object(monitor_ofertas, "evaluate_product",
                          return_value={"puntuacion": 70, "indicadores": []}):
            alertas = procesar_candidatos([item], {})
        self.assertEqual(len(alertas), 1)
        self.assertEqual(alertas[0]["descuento"], 70)
        self.assertEqual(alertas[0]["actual"], 0.0)

    def test_telegram_sin_precio_ni_porcentaje_no_se_publica(self):
        item = {
            "tienda": "Walmart MX",
            "titulo": "Pantalla Samsung 55 pulgadas 4K",
            "url": URL,
            "precio_actual": None,
            "precio_anterior": None,
            "descuento": 0,
            "descuento_declarado": None,
            "origen": "Ofertas Premium MX",
            "origen_link": "Telegram",
        }
        self.assertEqual(procesar_candidatos([item], {}), [])


class FormatoSinPrecioTests(unittest.TestCase):
    def test_alerta_sin_precio_no_muestra_cero(self):
        texto = format_alert({
            "descuento": 70,
            "actual": 0.0,
            "referencia": 0.0,
            "item": {
                "titulo": "Pantalla Samsung 55 pulgadas 4K",
                "tienda": "Walmart MX",
                "url": URL,
                "marca": "",
                "categoria": "",
            },
            "evaluacion": {"puntuacion": 70, "indicadores": []},
        })
        self.assertIn("no publicado en el grupo", texto)
        self.assertNotIn("$0.00", texto)


if __name__ == "__main__":
    unittest.main()
