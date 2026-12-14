"""Monta, calcula e lê um modelo 2D de solo no PLAXIS 2D pelo servidor de scripts (plxscripting).

O modelo é descrito por um dict independente de qualquer gerador:
    {"largura": W, "altura": Htot,                       # contorno retangular do solo
     "regioes": [{"material": nome, "pts": [(x, y), ...]}, ...],   # polígonos de solo
     "nivel_agua": [(x, y), ...] ou [],                  # NA global (fase inicial)
     "materiais": {nome: {"gamma", "gamma_sat", "E", "nu", "c", "phi"}}}
Variante "psi0" (psi = 0) ou "psiphi" (psi = phi, associado).
Material com "corte_tracao": False desliga o corte de tração do Mohr-Coulomb (padrão: ligado).

Fases: Initial (Gravity loading, por causa do terreno inclinado) -> Safety (redução phi-c).
Saída: FS = SumMsf da fase Safety, passos, convergência e, se o Output responder, o campo de
deformação cisalhante incremental da última etapa (para comparar com a superfície do LEM).

Os nomes de propriedades mudam entre versões do PLAXIS; cada ajuste tenta as grafias conhecidas
e registra qual funcionou (`self.log`). O piloto mostra o que vale na versão instalada.
"""
from __future__ import annotations

import math
import os
import time



class ErroPlaxis(RuntimeError):
    pass


def tentar(log, rotulo, *opcoes):
    erros = []
    for i, fn in enumerate(opcoes):
        try:
            r = fn()
            if i:
                log.append(f"{rotulo}: opção {i + 1}")
            return r
        except Exception as e:  # noqa: BLE001 - a API do PLAXIS levanta tipos variados
            erros.append(f"{type(e).__name__}: {e}")
    raise ErroPlaxis(f"{rotulo}: nenhuma opção funcionou -> " + " | ".join(erros))


def opcional(log, rotulo, *opcoes):
    try:
        return tentar(log, rotulo, *opcoes)
    except ErroPlaxis as e:
        log.append(f"[ignorado] {e}"[:400])
        return None


def definir(log, obj, nome, valor, alternativas=()):
    """setproperties primeiro: ele recusa nome errado. setattr num proxy do PLAXIS pode criar um
    atributo Python silencioso (foi o que zerou ERef e cRef no 1.º teste), por isso fica por último
    e só vale se a leitura de volta confirmar o valor."""
    nomes = (nome,) + tuple(alternativas)
    ops = [lambda n=n: obj.setproperties(n, valor) for n in nomes]
    for n in nomes:
        def via_attr(n=n):
            setattr(obj, n, valor)
            if not hasattr(getattr(obj, n), "value"):   # proxy real devolve objeto com .value
                raise ErroPlaxis(f"{n}: atributo local, não chegou ao PLAXIS")
        ops.append(via_attr)
    return tentar(log, f"{nome}={valor!r}", *ops)


def _valor(x):
    return getattr(x, "value", x)


class Plaxis2D:
    def __init__(self, porta, senha, host="localhost", malha=0.035, max_passos=200, porta_output=None,
                 com_campo=False, salvar_projeto=False, fatores=(1.0, 2.0, 4.0, 8.0)):
        from plxscripting.easy import new_server
        self._new_server = new_server
        self.host, self.senha = host, senha
        self.s_i, self.g_i = new_server(host, porta, password=senha)
        self.malha, self.max_passos = malha, max_passos
        self.porta_output = porta_output
        self.com_campo, self.salvar_projeto = com_campo, salvar_projeto
        self.fatores = tuple(fatores)
        self._porta_out = None
        self.log, self.diag = [], {}

    # ------------------------------------------------------------------ modelo
    def construir(self, p, variante, fator=1.0, msf_inc=None):
        """p: o dict do modelo descrito no topo do módulo."""
        g, log = self.g_i, self.log
        self.s_i.new()
        tentar(log, "plane strain / 15 nós",
               lambda: g.setproperties("ModelType", "Plane strain", "ElementType", "15-Noded"),
               lambda: (setattr(g.Project, "ModelType", "Plane strain"), setattr(g.Project, "ElementType", "15-Noded")))
        tentar(log, "unidades", lambda: g.setproperties("UnitForce", "kN", "UnitLength", "m", "UnitTime", "day",
                                                        "WaterWeight", 10.0))
        g.SoilContour.initializerectangular(0, 0, p["largura"], p["altura"])

        # materiais
        mats = {}
        for nome, m in p["materiais"].items():
            psi = 0.0 if variante == "psi0" else m["phi"]
            mat = g.soilmat()
            definir(log, mat, "Identification", nome)
            tentar(log, "SoilModel MC", lambda: mat.setproperties("SoilModel", 2))
            definir(log, mat, "DrainageType", "Drained")
            definir(log, mat, "gammaUnsat", m["gamma"])
            definir(log, mat, "gammaSat", m["gamma_sat"])
            definir(log, mat, "ERef", m["E"], ("Eref",))
            definir(log, mat, "nu", m["nu"])
            # fator > 1: resistência majorada só para a fase inicial ficar em equilíbrio (FS < 1);
            # o FS real é SumMsf / fator, porque a fase Safety reduz c e tan(phi) na mesma proporção
            c_uso = max(m["c"], 0.1) * fator             # c mínimo 0,1 kPa (estabilidade numérica)
            phi_uso = math.degrees(math.atan(fator * math.tan(math.radians(m["phi"]))))
            definir(log, mat, "cRef", c_uso, ("cref",))
            definir(log, mat, "phi", phi_uso)
            definir(log, mat, "psi", psi)
            if m.get("corte_tracao", True) is False:
                # Mohr-Coulomb sem corte de tração: o solo resiste à tração que o envelope permitir
                # (o padrão do PLAXIS é corte ligado com resistência à tração zero). Se a API não
                # aceitar, o caso dá erro em vez de calcular com o corte ligado sem avisar.
                definir(log, mat, "TensionCutOff", False, ("UseTensionCutOff", "TensionCutoff"))
                self.diag["corte_tracao"] = False
            mats[nome] = mat
            try:
                self.diag[f"material_{nome}"] = str(mat.echo())[:6000]
            except Exception as e:  # noqa: BLE001
                self.diag[f"material_{nome}"] = f"echo falhou: {e}"

        # solo por polígonos (modo Structures)
        g.gotostructures()
        for r in p["regioes"]:
            res = g.polygon(*[(x, y) for x, y in r["pts"]])
            solo = self._achar_solo(res)
            tentar(log, "atribuir material", lambda s=solo, n=r["material"]: s.setproperties("Material", mats[n]),
                   lambda s=solo, n=r["material"]: g.setmaterial(s, mats[n]))

        # NA (modo Flow conditions)
        na = p.get("nivel_agua") or []
        wl = None
        if na:
            g.gotoflow()
            wl = g.waterlevel(*na)
            if isinstance(wl, (list, tuple)):
                wl = wl[0]

        # malha
        g.gotomesh()
        tentar(log, "gerar malha", lambda: g.mesh(self.malha), lambda: g.mesh())

        # fases
        g.gotostages()
        fi = g.InitialPhase
        definir(log, fi, "DeformCalcType", "Gravity loading", ("CalculationType",))
        # o solo já nasce ativo na fase inicial; só reforça se a API aceitar
        opcional(log, "ativar solo", lambda: g.activate(g.Soils, fi),
                 lambda: [g.activate(s, fi) for s in g.Soils])
        if wl is not None:
            tentar(log, "NA global",
                   lambda: g.Water.GlobalWaterLevel.__setitem__(fi, wl),
                   lambda: g.setglobalwaterlevel(wl, fi),
                   lambda: g.makeglobal(wl),
                   lambda: setattr(g.Water, "GlobalWaterLevel", wl))
        fs = g.phase(fi)
        definir(log, fs, "DeformCalcType", "Safety", ("CalculationType",))
        opcional(log, "zerar deslocamentos", lambda: fs.Deform.setproperties("ResetDisplacementsToZero", True))
        opcional(log, "parâmetros de iteração manuais",
                 lambda: fs.Deform.setproperties("UseDefaultIterationParams", False))
        opcional(log, "max passos", lambda: fs.Deform.setproperties("MaxSteps", self.max_passos))
        if msf_inc:
            # incremento inicial do multiplicador Msf (padrão 0,1): maior nos taludes muito resistentes,
            # que precisam levar SumMsf a 8-11 e gastavam centenas de passos
            opcional(log, f"incremento Msf {msf_inc}",
                     lambda: fs.Deform.setproperties("Msf", msf_inc),
                     lambda: fs.setproperties("Msf", msf_inc),
                     lambda: fs.Deform.setproperties("IncrementalMsf", msf_inc),
                     lambda: fs.Deform.setproperties("MsfIncrement", msf_inc))
            self.diag["msf_inc_aplicado"] = not any("[ignorado] incremento Msf" in x for x in log)
        if not getattr(self, "_deform_ecoado", False):
            try:
                self.diag["deform_echo"] = str(fs.Deform.echo())[:4000]
                self._deform_ecoado = True
            except Exception:  # noqa: BLE001
                pass
        return fs

    def _achar_solo(self, res):
        itens = res if isinstance(res, (list, tuple)) else [res]
        for it in itens:
            nome = str(getattr(it, "Name", it))
            if "Soil" in nome:
                return it
        for it in itens:
            if hasattr(it, "Material"):
                return it
        raise ErroPlaxis(f"polygon() não devolveu o Soil: {itens}")

    # ------------------------------------------------------------------ cálculo
    def calcular(self, fase):
        t0 = time.time()
        tentar(self.log, "calcular", lambda: self.g_i.calculate(), lambda: self.g_i.calculate(fase))
        ok = _valor(getattr(fase, "CalculationResult", None))
        msf = tentar(self.log, "ler SumMsf", lambda: float(_valor(fase.Reached.SumMsf)),
                     lambda: float(_valor(fase.Reached.getproperty("SumMsf"))))
        passos = None
        try:
            passos = int(_valor(fase.Reached.CurrentStep)) if hasattr(fase.Reached, "CurrentStep") else None
        except Exception:  # noqa: BLE001
            pass
        return {"FS": msf, "calculo_ok": str(ok), "passos": passos, "t_calc": round(time.time() - t0, 2)}

    # ------------------------------------------------------------------ campo de deformação
    def _porta_do_output(self, fase):
        """g_i.view() abre o projeto no Output e devolve a porta do servidor do Output. No PLAXIS 2D
        2024.2 ele às vezes devolve algo sem porta válida quando o Output já está aberto (no lote,
        104 casos seguidos tentaram a porta 80); nesse caso vale a última porta que funcionou."""
        bruto = tentar(self.log, "abrir Output", lambda: self.g_i.view(fase))
        porta = None
        try:
            porta = int(_valor(bruto))
        except (TypeError, ValueError):
            import re
            achado = re.search(r"\d{4,5}", str(_valor(bruto)))
            porta = int(achado.group()) if achado else None
        if not porta or porta <= 0:
            self.log.append(f"view() devolveu {str(bruto)[:80]!r}; usando a porta anterior {self._porta_out}")
            porta = self.porta_output or self._porta_out
        if not porta:
            raise ErroPlaxis(f"porta do Output desconhecida (view devolveu {str(bruto)[:80]!r})")
        self._porta_out = porta
        return porta

    def _ler_campo(self, fase, destino_npz):
        import numpy as np
        porta = self._porta_do_output(fase)
        s_o, g_o = self._new_server(self.host, porta, password=self.senha)
        ph = g_o.Phases[-1]
        soil = g_o.ResultTypes.Soil
        rt = tentar(self.log, "tipo deformação",
                    lambda: soil.IncrementalDeviatoricStrain, lambda: soil.dGammaS, lambda: soil.DeltaGamma_s)
        X = np.array(g_o.getresults(ph, soil.X, "stresspoint"), float)
        Y = np.array(g_o.getresults(ph, soil.Y, "stresspoint"), float)
        V = np.array(g_o.getresults(ph, rt, "stresspoint"), float)
        np.savez_compressed(destino_npz, x=X, y=Y, dgamma=V)
        # sem g_o.close(): o Output fica aberto e o próximo view() só troca o projeto
        return {"campo": os.path.basename(destino_npz), "n_pontos": int(len(X)), "porta_output": porta}

    def campo(self, fase, destino_npz, limite_s=180):
        """Grava X, Y e a deformação cisalhante incremental da última etapa (stress points).
        Roda com tempo máximo: se o Output travar (ex.: janela de erro esperando clique), o caso
        segue só com o FS em vez de parar o lote."""
        import threading
        saida = {}

        def alvo():
            try:
                saida["r"] = self._ler_campo(fase, destino_npz)
            except Exception as e:  # noqa: BLE001
                saida["e"] = e

        t = threading.Thread(target=alvo, daemon=True)
        t.start()
        t.join(limite_s)
        if t.is_alive():
            raise ErroPlaxis(f"Output sem resposta em {limite_s} s (campo não extraído)")
        if "e" in saida:
            raise saida["e"]
        return saida["r"]

    def _apagar_projeto_anterior(self):
        import shutil
        proj = getattr(self, "_a_apagar", None)
        self._a_apagar = None
        if not proj:
            return
        for alvo in (proj, proj + "dat", os.path.splitext(proj)[0] + ".p2dxdat"):
            try:
                if os.path.isdir(alvo):
                    shutil.rmtree(alvo)
                elif os.path.exists(alvo):
                    os.remove(alvo)
            except OSError as e:
                self.log.append(f"[aviso] não apaguei {alvo}: {e}")

    # ------------------------------------------------------------------ caso inteiro
    def rodar(self, p, variante, pasta_saida=None, salvar_projeto=None, com_campo=None, msf_inc=None):
        """O Output só abre projeto salvo: com campo, salva antes de calcular e apaga depois
        (a menos que salvar_projeto). Sem campo, nem salva: só o FS da fase Safety."""
        salvar_projeto = self.salvar_projeto if salvar_projeto is None else salvar_projeto
        com_campo = self.com_campo if com_campo is None else com_campo
        self.log, self.diag = [], {}
        proj = os.path.join(pasta_saida, "modelo.p2dx") if pasta_saida else None
        for fator in self.fatores:
            fase = self.construir(p, variante, fator, msf_inc)
            if proj and (com_campo or salvar_projeto):
                tentar(self.log, "salvar projeto", lambda: self.g_i.save(proj), lambda: self.s_i.save(proj))
            r = self.calcular(fase)
            if r["FS"] > 1e-6:
                break
            # SumMsf = 0: a fase inicial não encontrou equilíbrio (talude com FS < 1)
            self.log.append(f"fator {fator}: sem equilíbrio na fase inicial; majorando a resistência")
        r["SumMsf"] = r["FS"]
        r["fator_inicial"] = fator
        r["FS"] = r["FS"] / fator if r["FS"] > 1e-6 else None
        if proj and com_campo and r["FS"]:
            # o Output carrega o projeto do disco: salvar depois do cálculo grava os resultados.
            # Sem isso, o Output às vezes não acha os resultados ("Failed to load project in Output")
            opcional(self.log, "salvar resultados", lambda: self.g_i.save(proj), lambda: self.s_i.save(proj))
            try:
                r.update(self.campo(fase, os.path.join(pasta_saida, "campo.npz")))
            except Exception as e:  # noqa: BLE001 - o FS vale mesmo sem o campo
                r["aviso_campo"] = str(e)[:300]
        self._apagar_projeto_anterior()   # depois do view(): o Output já trocou de projeto
        if proj and salvar_projeto:
            tentar(self.log, "salvar projeto calculado", lambda: self.g_i.save(proj), lambda: self.s_i.save(proj))
        elif proj and com_campo:
            self._a_apagar = proj        # só servia para o Output; apaga no próximo caso
        if r["FS"] is None:
            raise ErroPlaxis(f"sem equilíbrio inicial nem com resistência majorada {fator} vezes")
        r["log_api"] = self.log[:]
        if msf_inc:
            r["msf_inc"] = msf_inc
            r["msf_inc_aplicado"] = self.diag.get("msf_inc_aplicado")
        if "deform_echo" in self.diag:
            r["deform_echo"] = self.diag["deform_echo"]
        return r
