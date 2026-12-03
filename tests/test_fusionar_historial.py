import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from fusionar_historial import fusionar, main


class FusionarHistorialTests(unittest.TestCase):
    def test_no_pierde_entradas_de_ninguna_version(self):
        local = {"a": {"titulo": "A", "precio_maximo": 100, "ultima_actualizacion": "2026-11-25T10:00:00"}}
        remoto = {"b": {"titulo": "B", "precio_maximo": 200, "ultima_actualizacion": "2026-11-25T11:00:00"}}
        self.assertEqual(set(fusionar(local, remoto)), {"a", "b"})

    def test_gana_la_mas_reciente_y_precio_maximo_es_el_mayor(self):
        local = {"a": {"titulo": "A", "precio_maximo": 1000, "precio_actual": 500,
                       "ultima_actualizacion": "2026-11-25T10:00:00"}}
        remoto = {"a": {"titulo": "A nuevo", "precio_maximo": 800, "precio_actual": 700,
                        "ultima_actualizacion": "2026-11-25T12:00:00"}}
        fila = fusionar(local, remoto)["a"]
        self.assertEqual(fila["titulo"], "A nuevo")
        self.assertEqual(fila["precio_maximo"], 1000)

    def test_conserva_el_precio_alertado_mas_reciente(self):
        local = {"a": {"precio_alertado": 500, "ultima_alerta": "2026-11-25T10:00:00",
                       "ultima_actualizacion": "2026-11-25T10:00:00"}}
        remoto = {"a": {"precio_alertado": 400, "ultima_alerta": "2026-11-25T12:00:00",
                        "ultima_actualizacion": "2026-11-25T12:00:00"}}
        self.assertEqual(fusionar(local, remoto)["a"]["precio_alertado"], 400)

    def test_fusion_por_union_nunca_pierde_entradas(self):
        # La fusión es una unión por clave, así que por construcción no puede
        # perder entradas; la guarda del 10% en main() es una red de seguridad
        # ante un bug futuro, no un camino alcanzable hoy.
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "local.json")
            remoto = os.path.join(tmp, "remoto.json")
            salida = os.path.join(tmp, "salida.json")
            json.dump({f"k{i}": {"ultima_actualizacion": "2026-11-25T10:00:00"} for i in range(100)},
                      open(local, "w", encoding="utf-8"))
            json.dump({f"k{i}": {"ultima_actualizacion": "2026-11-25T10:00:00"} for i in range(10)},
                      open(remoto, "w", encoding="utf-8"))
            self.assertEqual(main(["fusionar_historial.py", local, remoto, salida]), 0)
            self.assertEqual(len(json.load(open(salida, encoding="utf-8"))), 100)

    def test_json_invalido_no_escribe_salida(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "local.json")
            remoto = os.path.join(tmp, "remoto.json")
            salida = os.path.join(tmp, "salida.json")
            open(local, "w", encoding="utf-8").write("{roto")
            json.dump({}, open(remoto, "w", encoding="utf-8"))
            # El ::error:: que imprime main() es el comportamiento real ante
            # un JSON roto, pero en el test es deliberado: se silencia para
            # que GitHub no lo marque como error de la ejecución (en #548 y
            # #549 aparecía como anotación de error aunque los 214 tests pasaban).
            with contextlib.redirect_stderr(io.StringIO()):
                resultado = main(["fusionar_historial.py", local, remoto, salida])
            self.assertEqual(resultado, 1)
            self.assertFalse(os.path.exists(salida))


if __name__ == "__main__":
    unittest.main()
