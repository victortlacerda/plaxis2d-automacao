"""Teste sem PLAXIS (plxscripting falso):  python testes/teste_fake.py"""
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI / "fakes"), str(AQUI.parent)]
from plaxis2d import Plaxis2D  # noqa: E402

MODELO = {"largura": 45.0, "altura": 25.0,
          "regioes": [{"material": "solo", "pts": [(0, 0), (45, 0), (45, 25), (30, 25), (20, 15), (0, 15)]}],
          "nivel_agua": [(0, 15), (20, 15), (40, 20), (45, 20)],
          "materiais": {"solo": {"gamma": 18, "gamma_sat": 20, "E": 30000, "nu": 0.3, "c": 10, "phi": 30}}}

if __name__ == "__main__":
    for var in ("psi0", "psiphi"):
        r = Plaxis2D(10000, "senha").rodar(MODELO, var)
        assert r["FS"] > 0, r
        print(var, r["FS"])
    fraco = dict(MODELO, materiais={"solo": dict(MODELO["materiais"]["solo"], c=0.0, phi=20)})
    r = Plaxis2D(10000, "senha").rodar(fraco, "psi0")
    assert r["fator_inicial"] == 2.0 and abs(r["FS"] - (r["SumMsf"] / 2)) < 1e-9, r
    print("FS < 1:", round(r["FS"], 4), "fator", r["fator_inicial"])
    print("OK")
