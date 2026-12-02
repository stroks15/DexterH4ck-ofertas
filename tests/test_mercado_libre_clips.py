import base64
import json
import unittest
from unittest.mock import Mock

from scrapers.mercado_libre_api import MercadoLibreApi, resolver_link_clips


def _respuesta(payload, status=200):
    respuesta = Mock(status_code=status)
    respuesta.json.return_value = payload
    respuesta.headers = {}
    return respuesta


class MercadoLibreClipsTests(unittest.TestCase):
    def _client(self):
        client = MercadoLibreApi()
        client.token = ""
        client.delay = 0
        return client

    def test_discover_propaga_thumbnail_como_imagen(self):
        client = self._client()
        client.search = Mock(return_value=[{
            "id": "MLM123",
            "title": "Producto de prueba",
            "price": 100,
            "original_price": 200,
            "permalink": "https://articulo.mercadolibre.com.mx/MLM-123-producto",
            "thumbnail": "https://http2.mlstatic.com/thumb.jpg",
            "category_id": "MLM1234",
        }])
        rows = client.discover()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["imagen"], "https://http2.mlstatic.com/thumb.jpg")
        self.assertEqual(rows[0]["descuento"], 50)

    def test_get_item_devuelve_titulo_precio_permalink_y_foto(self):
        client = self._client()
        client._get = Mock(return_value=_respuesta({
            "id": "MLM4121479364",
            "title": "Producto de prueba Clips",
            "price": 5579,
            "original_price": 8000,
            "permalink": "https://articulo.mercadolibre.com.mx/MLM-4121479364-producto",
            "category_id": "MLM1234",
            "pictures": [{"secure_url": "https://http2.mlstatic.com/foto.jpg"}],
            "thumbnail": "https://http2.mlstatic.com/thumb.jpg",
        }))
        item = client.get_item("MLM4121479364")
        self.assertIsNotNone(item)
        self.assertEqual(item["titulo"], "Producto de prueba Clips")
        self.assertEqual(item["precio_actual"], 5579)
        self.assertEqual(item["precio_anterior"], 8000)
        self.assertEqual(item["descuento"], 30)
        self.assertEqual(item["imagen"], "https://http2.mlstatic.com/foto.jpg")
        self.assertEqual(item["url"], "https://articulo.mercadolibre.com.mx/MLM-4121479364-producto")
        self.assertEqual(item["categoria"], "MLM1234")

    def test_get_item_sin_foto_usa_thumbnail(self):
        client = self._client()
        client._get = Mock(return_value=_respuesta({
            "id": "MLM1", "title": "Sin pictures", "price": 100,
            "permalink": "https://articulo.mercadolibre.com.mx/MLM-1-x",
            "pictures": [], "thumbnail": "https://http2.mlstatic.com/t.jpg",
        }))
        self.assertEqual(client.get_item("MLM1")["imagen"], "https://http2.mlstatic.com/t.jpg")

    def test_get_item_con_token_completa_con_prices(self):
        client = self._client()
        client.token = "test-token"

        def fake_get(path, params):
            if path.endswith("/prices"):
                return _respuesta({"prices": [
                    {"type": "promotion", "amount": 100, "regular_amount": 400},
                ]})
            return _respuesta({
                "id": "MLM2", "title": "Con token", "price": 999,
                "permalink": "https://articulo.mercadolibre.com.mx/MLM-2-x",
                "pictures": [{"secure_url": "https://http2.mlstatic.com/f.jpg"}],
            })

        client._get = Mock(side_effect=fake_get)
        item = client.get_item("MLM2")
        self.assertEqual(item["precio_actual"], 100)
        self.assertEqual(item["precio_anterior"], 400)
        self.assertEqual(item["descuento"], 75)

    def test_get_item_devuelve_none_con_403(self):
        client = self._client()
        client._get = Mock(return_value=_respuesta({"message": "forbidden"}, status=403))
        self.assertIsNone(client.get_item("MLM4121479364"))

    def test_get_item_rechaza_id_invalido(self):
        self.assertIsNone(self._client().get_item("no-es-un-id"))

    def test_resolver_clips_extrae_id_del_query(self):
        client = self._client()
        client._get = Mock(return_value=_respuesta({
            "id": "MLM4121479364", "title": "Producto Clips", "price": 100,
            "permalink": "https://articulo.mercadolibre.com.mx/MLM-4121479364-x",
            "pictures": [{"secure_url": "https://http2.mlstatic.com/f.jpg"}],
        }))
        url = ("https://www.mercadolibre.com.mx/clips/?id=MLM4121479364"
               "&item_id=MLM4121479364&short_id=Xsi7IA")
        item = resolver_link_clips(url, client=client)
        self.assertIsNotNone(item)
        self.assertEqual(item["item_id"], "MLM4121479364")

    def test_resolver_clips_extrae_id_del_context_base64(self):
        context = base64.urlsafe_b64encode(json.dumps({
            "clips_experience": True, "origin": "share",
            "contents": [{"type": "item", "item_id": "MLM4121479364", "short_id": "Xsi7IA"}],
        }).encode()).decode().rstrip("=")
        client = self._client()
        client._get = Mock(return_value=_respuesta({
            "id": "MLM4121479364", "title": "Producto Clips", "price": 100,
            "permalink": "https://articulo.mercadolibre.com.mx/MLM-4121479364-x",
            "pictures": [],
            "thumbnail": "https://http2.mlstatic.com/t.jpg",
        }))
        item = resolver_link_clips(f"https://www.mercadolibre.com.mx/clips/?context={context}", client=client)
        self.assertIsNotNone(item)
        self.assertEqual(item["item_id"], "MLM4121479364")

    def test_resolver_sin_id_devuelve_none(self):
        self.assertIsNone(resolver_link_clips("https://www.mercadolibre.com.mx/ofertas", client=self._client()))
        self.assertIsNone(resolver_link_clips("", client=self._client()))


if __name__ == "__main__":
    unittest.main()
