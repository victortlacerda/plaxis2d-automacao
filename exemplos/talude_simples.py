"""Exemplo: um talude de 10 m a 45° no PLAXIS 2D já aberto com o servidor de scripts ligado.

    python exemplos/talude_simples.py <porta> <arquivo_com_a_senha>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plaxis2d import Plaxis2D  # noqa: E402

modelo = {"largura": 45.0, "altura": 25.0,
          "regioes": [{"material": "solo", "pts": [(0, 0), (45, 0), (45, 25), (30, 25), (20, 15), (0, 15)]}],
          "nivel_agua": [],
          "materiais": {"solo": {"gamma": 18, "gamma_sat": 20, "E": 30000, "nu": 0.3, "c": 10, "phi": 30}}}

porta, arq = int(sys.argv[1]), sys.argv[2]
senha = Path(arq).read_text(encoding="utf-8").strip()
r = Plaxis2D(porta, senha).rodar(modelo, "psi0")
print(f"FS (SumMsf) = {r['FS']:.3f} em {r['t_calc']} s")
