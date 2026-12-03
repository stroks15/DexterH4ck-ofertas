"""Carril de rescate: liquidaciones que hoy se pierden por las reglas estrictas.

La publicación normal (50-99%, link directo, título, precio anterior) no
cambia. Lo que antes se descartaba en silencio ahora se clasifica como
rescate (solo si cumple las condiciones), se audita en
revision_pendiente.json y NUNCA va al canal principal.
"""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import monitor_ofertas
from monitor_ofertas import (
    RESCATE_MAX_POR_DIA,
    ULTIMOS_DESCARTES,
    ULTIMOS_RESCATES,
    cargar_revision,
    clasificar_rescate,
    formatear_rescate,
    procesar_candidatos,
    procesar_candidatos_con_rescate,
    registrar_rescates,
    enviar_rescates,
)
from core.offer_identity import history_key


def _item(titulo="Televisión de prueba", precio_actual=600, precio_anterior=1000,
          url="https://www.walmart.com.mx/ip/television-prueba/123456", tienda="Walmart MX",
          **extra):
    item = {
        "tienda": tienda,
        "titulo": titulo,
        "url": url,
        "precio_actual": precio_actual,
        "precio_anterior": precio_anterior,
    }
    item.update(extra)
    return item


def _rescate(clave, actual=600, descuento=40, motivo="descuento_30_49", titulo="Televisión de prueba"):
    return {
        "clave": clave,
        "item": _item(titulo=titulo, precio_actual=actual, precio_anterior=1000),
        "actual": actual,
        "referencia": 1000,
        "descuento": descuento,
        "motivo_rescate": motivo,
        "titulo_dudoso": False,
    }


class TestCarrilRescate(unittest.TestCase):
    def test_40_porciento_con_referencia_va_al_rescate_no_al_canal_principal(self):
        # Antes: descuento 40% < 50% -> se descartaba en silencio.
        alertas, rescates, descartes = procesar_candidatos_con_rescate(
            [_item(precio_actual=600, precio_anterior=1000)], {}
        )
        self.assertEqual(alertas, [])
        self.assertEqual(len(rescates), 1)
        self.assertEqual(rescates[0]["motivo_rescate"], "descuento_30_49")
        self.assertEqual(rescates[0]["descuento"], 40)
        self.assertEqual(descartes.get("descuento_30_49"), 1)
        # La publicación normal sigue intacta: 60% sí se publica y no se rescata.
        alertas, rescates, _ = procesar_candidatos_con_rescate(
            [_item(precio_actual=400, precio_anterior=1000)], {}
        )
        self.assertEqual(len(alertas), 1)
        self.assertEqual(rescates, [])

    def test_precio_verificado_sin_referencia_con_precio_maximo_entra_al_rescate(self):
        # Sin precio anterior de la fuente: la referencia viene del historial.
        item = _item(precio_actual=600, precio_anterior=None)
        clave = history_key(item)
        historial = {clave: {"precio_maximo": 1000}}
        alertas, rescates, _ = procesar_candidatos_con_rescate([item], historial)
        self.assertEqual(alertas, [])
        self.assertEqual(len(rescates), 1)
        self.assertEqual(rescates[0]["motivo_rescate"], "descuento_30_49")
        # Telemetría en el historial: descuento, referencia y motivo guardados.
        entrada = historial[clave]
        self.assertEqual(entrada.get("descuento"), 40)
        self.assertEqual(entrada.get("precio_anterior"), 1000)
        self.assertEqual(entrada.get("motivo_descarte"), "rescate:descuento_30_49")

    def test_precio_sin_referencia_con_senal_de_liquidacion_entra_al_rescate(self):
        item = _item(
            titulo="Televisión liquidación outlet",
            precio_actual=899, precio_anterior=None,
        )
        alertas, rescates, _ = procesar_candidatos_con_rescate([item], {})
        self.assertEqual(alertas, [])
        self.assertEqual(len(rescates), 1)
        self.assertEqual(rescates[0]["motivo_rescate"], "sin_referencia")
        # El mensaje de rescate no inventa porcentaje.
        texto = formatear_rescate({
            "titulo": "Televisión liquidación outlet", "tienda": "Walmart MX",
            "url": item["url"], "precio_actual": 899, "precio_anterior": None,
            "descuento": 0, "motivo_de_descarte": "sin_referencia",
            "titulo_dudoso": False,
        })
        self.assertIn("sin referencia", texto)
        self.assertNotIn("40%", texto)

    def test_casos_que_nunca_entran_al_rescate(self):
        # (1) Sin título: la línea era solo precio + mensualidades.
        sin_titulo = _item(
            titulo="$ 5,579 00 precio actual $5,579.00 Hasta 12 meses sin intereses",
            precio_actual=5579, precio_anterior=None,
            url="https://www.walmart.com.mx/ip/producto/123456",
        )
        # (2) Sin URL directa: link a búsqueda general.
        sin_url = _item(
            titulo="Televisión de prueba", precio_actual=600, precio_anterior=1000,
            url="https://www.walmart.com.mx/search?q=television",
        )
        alertas, rescates, descartes = procesar_candidatos_con_rescate(
            [sin_titulo, sin_url], {}
        )
        self.assertEqual(alertas, [])
        self.assertEqual(rescates, [])
        self.assertEqual(descartes.get("titulo_vacio"), 1)
        self.assertEqual(descartes.get("url_no_directa"), 1)
        # (3) Bomba 97%: nunca se clasifica como rescate (si es publicable
        # va por el canal normal; si está bloqueada, tampoco va al rescate).
        self.assertIsNone(clasificar_rescate(
            _item(titulo="Televisión C de prueba", precio_actual=30, precio_anterior=1000,
                  url="https://www.walmart.com.mx/ip/television-c/333333"),
            30, 1000, 97,
        ))
        # (4) Referencia que solo era un gramaje: nunca entra.
        self.assertIsNone(clasificar_rescate(
            _item(precio_actual=600, precio_anterior=None),
            600, 0, 0, motivo_sanear="anterior_igual_a_gramaje",
        ))
        # (5) Descuento 20% sin señal: tampoco entra.
        self.assertIsNone(clasificar_rescate(
            _item(precio_actual=800, precio_anterior=1000),
            800, 1000, 20,
        ))

    def test_tope_diario_de_5_y_antirepeticion_de_7_dias(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "revision_pendiente.json")
            rescates = [
                _rescate(f"walmart|code:100{i}", actual=600 - i * 10, descuento=40)
                for i in range(7)
            ]
            a_enviar = registrar_rescates(rescates, ruta=ruta, hoy="2026-12-02")
            self.assertEqual(len(a_enviar), RESCATE_MAX_POR_DIA)
            revision = cargar_revision(ruta)
            self.assertEqual(len(revision), 7)
            enviados = [v for v in revision.values() if v["estado"] == "enviado"]
            pendientes = [v for v in revision.values() if v["estado"] == "pendiente"]
            self.assertEqual(len(enviados), 5)
            self.assertEqual(len(pendientes), 2)
            # Expiración a 7 días: cada entrada expira el 2026-12-09.
            self.assertTrue(all(v["expira"] == "2026-12-09" for v in revision.values()))
            # Mismo día y mismo precio: anti-repetición, no se reenvía nada.
            self.assertEqual(registrar_rescates(rescates, ruta=ruta, hoy="2026-12-02"), [])
            # Bajada >=10% al día siguiente (tope del día anterior ya no
            # cuenta): esa sí se vuelve a enviar pese a la anti-repetición.
            caida = [_rescate("walmart|code:1000", actual=500, descuento=50)]
            a_enviar = registrar_rescates(caida, ruta=ruta, hoy="2026-12-03")
            self.assertEqual(len(a_enviar), 1)
            self.assertEqual(a_enviar[0]["clave"], "walmart|code:1000")

    def test_telemetria_de_motivos_en_el_resumen(self):
        # Un lote mixto: 60% publica, 40% rescata, sin título se descarta.
        lote = [
            _item(titulo="Televisión A de prueba", precio_actual=400, precio_anterior=1000,
                  url="https://www.walmart.com.mx/ip/television-a/111111"),
            _item(titulo="Televisión B de prueba", precio_actual=600, precio_anterior=1000,
                  url="https://www.walmart.com.mx/ip/television-b/222222"),
            _item(titulo="$ 5,579 00 precio actual $5,579.00 Hasta 12 meses sin intereses",
                  precio_actual=5579, precio_anterior=None,
                  url="https://www.walmart.com.mx/ip/producto/123456"),
        ]
        alertas = procesar_candidatos(lote, {})
        self.assertEqual(len(alertas), 1)
        self.assertEqual(len(ULTIMOS_RESCATES), 1)
        self.assertEqual(ULTIMOS_DESCARTES.get("descuento_30_49"), 1)
        self.assertEqual(ULTIMOS_DESCARTES.get("titulo_vacio"), 1)
        # La telemetría vive en el historial de la entrada rescatada.
        clave_rescate = history_key(lote[1])
        # procesar_candidatos actualiza el historial que se le pasó; se verifica
        # con una llamada directa que conserva los campos nuevos.
        historial = {}
        procesar_candidatos_con_rescate([lote[1]], historial)
        self.assertEqual(historial[clave_rescate].get("motivo_descarte"), "rescate:descuento_30_49")
        self.assertEqual(historial[clave_rescate].get("descuento"), 40)

    def test_sin_canal_de_revision_no_se_envia_nada(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TELEGRAM_REVIEW_CHAT_ID", None)
            with patch("monitor_ofertas.enviar_telegram") as enviar:
                enviadas, fallidas = enviar_rescates([{
                    "titulo": "TV", "tienda": "Walmart MX",
                    "url": "https://www.walmart.com.mx/ip/tv/123456",
                    "precio_actual": 600, "precio_anterior": 1000,
                    "descuento": 40, "motivo_de_descarte": "descuento_30_49",
                    "titulo_dudoso": False,
                }])
        self.assertEqual((enviadas, fallidas), (0, 0))
        enviar.assert_not_called()

    def test_con_canal_de_revision_se_envia_con_motivo_y_sin_porcentaje_inventado(self):
        entrada = {
            "titulo": "Televisión de prueba", "tienda": "Walmart MX",
            "url": "https://www.walmart.com.mx/ip/television-prueba/123456",
            "precio_actual": 600, "precio_anterior": 1000,
            "descuento": 40, "motivo_de_descarte": "descuento_30_49",
            "titulo_dudoso": False,
        }
        texto = formatear_rescate(entrada)
        self.assertIn("40%", texto)
        self.assertIn("REVISI", texto)
        with patch.dict(os.environ, {"TELEGRAM_REVIEW_CHAT_ID": "-100999"}):
            with patch("monitor_ofertas.enviar_telegram", return_value=True) as enviar, \
                    patch("monitor_ofertas._canal_revision_accesible", return_value=True):
                enviadas, fallidas = enviar_rescates([entrada])
        self.assertEqual((enviadas, fallidas), (1, 0))
        _, kwargs = enviar.call_args
        self.assertEqual(kwargs.get("chat_id"), "-100999")

    def test_canal_no_accesible_no_gasta_intentos(self):
        # Ejecución #549: los 5 rescates fallaron con "chat not found".
        # El preflight lo detecta una vez y no se intenta enviar ninguno.
        entrada = {
            "titulo": "Televisión de prueba", "tienda": "Walmart MX",
            "url": "https://www.walmart.com.mx/ip/television-prueba/123456",
            "precio_actual": 600, "precio_anterior": 1000,
            "descuento": 40, "motivo_de_descarte": "descuento_30_49",
            "titulo_dudoso": False,
        }
        with patch.dict(os.environ, {"TELEGRAM_REVIEW_CHAT_ID": "-100999"}):
            with patch("monitor_ofertas.enviar_telegram") as enviar, \
                    patch("monitor_ofertas._canal_revision_accesible", return_value=False):
                enviadas, fallidas = enviar_rescates([entrada])
        self.assertEqual((enviadas, fallidas), (0, 1))
        enviar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
