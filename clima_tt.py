# -*- coding: utf-8 -*-
"""Clima histórico propio de cada punto para proyectar la ventana del graminicida de barbecho.

La ventana (600–800 °Cd desde las primeras plántulas) suma el tiempo térmico del clima registrado hasta hoy y, de ahí en
adelante, el tiempo térmico diario medio de cada día del año. Las apps de los 8 sitios tienen el suyo en sus parámetros;
sin esto, el explorador usaba el de Bordenave para cualquier punto. Acá se calcula el de cada punto con ERA5-Land/ERA5
(Open-Meteo) de 2011 a 2025, con el mismo tiempo térmico de la app (base 2, óptima 20, crítica 30 °C), media por día del
año suavizada 15 días.

* Localidades de ``localidades.json``: lo guarda el workflow ``clima_tipico.yml`` en ``clima/tt_<id>.json``
  (``python clima_tt.py``; solo recalcula las que faltan o cambiaron de lugar).
* Punto elegido en la web o en «Nueva localidad»: la app lo calcula en vivo la primera vez (``calcular``).
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import clima_openmeteo as clima
import localidades as L
from lolium_comun import alerta_lolmu as al

DESDE, HASTA = 2011, 2025
VENTANA_SUAVIZADO = 15
MIN_ANIOS = 10
DIR = L.BASE / "clima"


def archivo(id_loc: str) -> Path:
    return DIR / f"tt_{id_loc}.json"


def calcular(lat: float, lon: float, desde: int = DESDE, hasta: int = HASTA, pausa_s: float = 0.3) -> dict | None:
    """Tiempo térmico diario medio por día del año (366 valores) en el punto, o None si faltan años."""
    series = []
    for anio in range(desde, hasta + 1):
        df = clima.reanalisis(lat, lon, date(anio, 1, 1), date(anio, 12, 31))
        if df is not None and not df.empty:
            df = df.dropna(subset=["TMAX", "TMIN"])
            if len(df) >= 300:
                series.append(al.tiempo_termico(df))
        time.sleep(pausa_s)
    if len(series) < MIN_ANIOS:
        return None
    return {"lat": lat, "lon": lon, "desde": desde, "hasta": hasta, "anios": len(series), "tt": suavizar(series)}


def suavizar(series: list[pd.Series]) -> list[float]:
    """Media por día del año (mismo índice que ``AlertaLolmu.clima_tt``) y media móvil circular de 15 días."""
    s = pd.concat(series)
    media = s.groupby(s.index.dayofyear).mean().reindex(range(1, 367))
    media = media.interpolate(limit_direction="both")  # el día 366 solo existe en años bisiestos
    v = media.to_numpy(float)
    m = VENTANA_SUAVIZADO // 2
    ext = np.concatenate([v[-m:], v, v[:m]])
    return [round(float(x), 3) for x in np.convolve(ext, np.ones(VENTANA_SUAVIZADO) / VENTANA_SUAVIZADO, mode="valid")]


def guardado(loc: dict) -> list[float] | None:
    """Clima histórico guardado de una localidad de la lista, si es del mismo lugar."""
    ruta = archivo(loc["id"])
    if not ruta.is_file():
        return None
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if abs(d.get("lat", 99) - loc["lat"]) > 1e-4 or abs(d.get("lon", 99) - loc["lon"]) > 1e-4 or len(d.get("tt", [])) != 366:
        return None
    return d["tt"]


def params_con_clima(base: Path, nombre: str, tt: list[float]) -> Path:
    """Copia de los parámetros con el clima histórico del punto como el de la localidad ``nombre`` (``curva_tt``)."""
    clave = hashlib.sha1(f"{base}|{base.stat().st_mtime}|{nombre}|{json.dumps(tt)}".encode()).hexdigest()[:16]
    destino = Path(tempfile.gettempdir()) / "lolium_localidades" / f"params_{clave}.json"
    if not destino.is_file():
        p = json.loads(Path(base).read_text(encoding="utf-8"))
        k = p.setdefault("curva_tt", {})
        k.setdefault("tt_diario_clima_sitio", {})[nombre] = tt
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
        tmp.replace(destino)
    return destino


def main() -> int:
    """Calcula y guarda el clima histórico de las localidades de ``localidades.json`` que no lo tengan."""
    DIR.mkdir(parents=True, exist_ok=True)
    fallas = 0
    for loc in L.cargar()["localidades"]:
        if guardado(loc) is not None:
            continue
        print(f"{loc['nombre']}: bajando {DESDE}–{HASTA}…", flush=True)
        r = calcular(loc["lat"], loc["lon"])
        if not r:
            print(f"  no se pudo calcular ({loc['nombre']})", file=sys.stderr)
            fallas += 1
            continue
        r["calculado"] = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%Y-%m-%d %H:%M")
        r["descripcion"] = ("Tiempo térmico diario medio por día del año (°Cd; base 2, óptima 20, crítica 30 °C) con "
                            f"ERA5-Land/ERA5 (Open-Meteo) {DESDE}–{HASTA}, suavizado {VENTANA_SUAVIZADO} días. Proyecta la "
                            "ventana del graminicida de barbecho más allá del último día con clima.")
        archivo(loc["id"]).write_text(json.dumps(r, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  guardado {archivo(loc['id']).name} ({r['anios']} años)")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
