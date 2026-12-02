"""Fusiona dos versiones de historial_ofertas.json (local y remota).

Uso:
    python3 scripts/fusionar_historial.py <local.json> <remoto.json> <salida.json>

Reglas por clave (sin borrar entradas de ninguna de las dos versiones):
- Gana la entrada con mayor `ultima_actualizacion` (la más reciente).
- `precio_maximo` es el máximo de ambas (nunca se pierde una referencia alta,
  que es justo lo que alimenta la detección de descuentos).
- `precio_alertado` / `ultima_alerta` se conservan de la entrada que tenga la
  `ultima_alerta` más reciente, para no re-alertar algo ya enviado.

Seguridad: si el resultado fusionado perdería más del 10% de las entradas
respecto a la versión más grande, imprime `::warning::` y sale con código 2
sin escribir la salida, para que el workflow NO commitee esa pérdida.
Si algún archivo no es un JSON válido, sale con código 1 sin escribir nada.
"""

from __future__ import annotations

import json
import sys


def _cargar(ruta: str) -> dict:
    with open(ruta, "r", encoding="utf-8") as archivo:
        datos = json.load(archivo)
    if not isinstance(datos, dict):
        raise ValueError(f"{ruta} no contiene un objeto JSON")
    return datos


def _fecha(entrada: dict, campo: str) -> str:
    valor = (entrada or {}).get(campo)
    return str(valor) if isinstance(valor, str) else ""


def fusionar(local: dict, remoto: dict) -> dict:
    resultado: dict = {}
    for clave in set(local) | set(remoto):
        a = local.get(clave) if isinstance(local.get(clave), dict) else {}
        b = remoto.get(clave) if isinstance(remoto.get(clave), dict) else {}
        # La más reciente gana como base.
        base = dict(a if _fecha(a, "ultima_actualizacion") >= _fecha(b, "ultima_actualizacion") else b)
        # precio_maximo: el mayor de ambas, nunca se pierde referencia.
        maximos = [v for v in (a.get("precio_maximo"), b.get("precio_maximo")) if isinstance(v, (int, float))]
        if maximos:
            base["precio_maximo"] = max(maximos)
        # precio_alertado: el de la alerta más reciente.
        if _fecha(b, "ultima_alerta") > _fecha(a, "ultima_alerta") and b.get("precio_alertado") is not None:
            base["precio_alertado"] = b.get("precio_alertado")
            base["ultima_alerta"] = b.get("ultima_alerta")
        elif _fecha(a, "ultima_alerta") > _fecha(b, "ultima_alerta") and a.get("precio_alertado") is not None:
            base["precio_alertado"] = a.get("precio_alertado")
            base["ultima_alerta"] = a.get("ultima_alerta")
        resultado[clave] = base
    return resultado


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("Uso: fusionar_historial.py <local.json> <remoto.json> <salida.json>", file=sys.stderr)
        return 1
    _, ruta_local, ruta_remota, ruta_salida = argv
    try:
        local = _cargar(ruta_local)
        remoto = _cargar(ruta_remota)
    except (OSError, ValueError) as exc:
        print(f"::error::Fusión abortada: no se pudo leer el historial ({exc})", file=sys.stderr)
        return 1
    fusionado = fusionar(local, remoto)
    mayor = max(len(local), len(remoto))
    if mayor and len(fusionado) < 0.9 * mayor:
        print(
            f"::warning::La fusión perdería >10% de entradas "
            f"({len(fusionado)} de {mayor}); no se escribe la salida.",
            file=sys.stderr,
        )
        return 2
    with open(ruta_salida, "w", encoding="utf-8") as archivo:
        json.dump(fusionado, archivo, ensure_ascii=False, indent=2)
    print(f"Historial fusionado: local={len(local)} remoto={len(remoto)} resultado={len(fusionado)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
