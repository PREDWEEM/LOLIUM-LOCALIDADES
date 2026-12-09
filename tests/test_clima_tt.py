import json

import numpy as np
import pandas as pd

import clima_tt


def _anio(a, tmedia_base=15.0):
    f = pd.date_range(f"{a}-01-01", f"{a}-12-31")
    t = tmedia_base + 8 * np.cos(2 * np.pi * (f.dayofyear - 15) / 365)  # verano cálido, invierno frío
    return pd.DataFrame({"Fecha": f, "TMAX": t + 6, "TMIN": t - 6, "Prec": 0.0})


def test_calcular_y_suavizar(monkeypatch):
    llamadas = []
    monkeypatch.setattr(clima_tt.clima, "reanalisis", lambda lat, lon, ini, fin: llamadas.append(ini.year) or _anio(ini.year))
    monkeypatch.setattr(clima_tt.time, "sleep", lambda s: None)
    r = clima_tt.calcular(-37.3, -59.1)
    assert llamadas == list(range(2011, 2026)) and r["anios"] == 15 and len(r["tt"]) == 366
    tt = np.array(r["tt"])
    assert tt[15] > tt[196]  # enero suma más tiempo térmico que julio
    assert np.all(np.isfinite(tt)) and abs(tt[0] - tt[365]) < 0.5  # suavizado circular, sin salto en fin de año


def test_un_punto_mas_calido_llega_antes_a_la_ventana(monkeypatch):
    monkeypatch.setattr(clima_tt.time, "sleep", lambda s: None)
    monkeypatch.setattr(clima_tt.clima, "reanalisis", lambda lat, lon, ini, fin: _anio(ini.year, 13.0))
    frio = np.array(clima_tt.calcular(-38.0, -60.0)["tt"])
    monkeypatch.setattr(clima_tt.clima, "reanalisis", lambda lat, lon, ini, fin: _anio(ini.year, 17.0))
    calido = np.array(clima_tt.calcular(-33.9, -60.6)["tt"])
    dia = lambda tt: int(np.argmax(np.cumsum(tt[59:]) >= 600))  # noqa: E731  (días desde el 1/03 hasta 600 °Cd)
    assert dia(calido) < dia(frio)


def test_pocos_anios_no_alcanza(monkeypatch):
    monkeypatch.setattr(clima_tt.time, "sleep", lambda s: None)
    monkeypatch.setattr(clima_tt.clima, "reanalisis",
                        lambda lat, lon, ini, fin: _anio(ini.year) if ini.year > 2020 else pd.DataFrame())
    assert clima_tt.calcular(-37.0, -60.0) is None


def test_guardado_y_parametros(tmp_path, monkeypatch):
    monkeypatch.setattr(clima_tt, "DIR", tmp_path)
    loc = {"id": "tandil", "nombre": "Tandil", "lat": -37.3217, "lon": -59.1332}
    tt = [10.0] * 366
    (tmp_path / "tt_tandil.json").write_text(json.dumps({"lat": loc["lat"], "lon": loc["lon"], "tt": tt}), encoding="utf-8")
    assert clima_tt.guardado(loc) == tt
    assert clima_tt.guardado({**loc, "lat": -37.5}) is None  # otro lugar: no sirve
    base = clima_tt.L.BASE / clima_tt.L.PARAMS_REGIONAL
    p = json.loads(clima_tt.params_con_clima(base, "Tandil", tt).read_text(encoding="utf-8"))
    assert p["curva_tt"]["tt_diario_clima_sitio"]["Tandil"] == tt
    assert "Azul" in p["curva_tt"]["tt_diario_clima_sitio"]  # conserva los de los sitios


def test_la_alerta_usa_el_clima_del_punto(monkeypatch):
    import os
    from lolium_comun import alerta_lolmu as al
    base = clima_tt.L.BASE / clima_tt.L.PARAMS_REGIONAL
    monkeypatch.setenv("LOLIUM_ALERTA_PARAMS", str(clima_tt.params_con_clima(base, "Tandil", [7.5] * 366)))
    import importlib
    importlib.reload(al)
    m = al.AlertaLolmu()
    assert np.allclose(m.clima_tt("Tandil"), 7.5)
    assert not np.allclose(m.clima_tt("Otro lugar"), 7.5)  # sin clima propio, el de Bordenave
    os.environ.pop("LOLIUM_ALERTA_PARAMS", None)
    importlib.reload(al)
