"""plxscripting falso: aceita a API usada em geo/plaxis2d.py e devolve um SumMsf plausível."""
import math


class Val:
    def __init__(self, v):
        self.value = v


class Obj:
    def __init__(self, nome, g=None):
        self.__dict__["Name"] = nome
        self.__dict__["_g"] = g

    def setproperties(self, *a):
        for k, v in zip(a[::2], a[1::2]):
            setattr(self, k, v)

    def echo(self):
        return repr({k: v for k, v in self.__dict__.items() if not k.startswith("_")})

    def __setattr__(self, k, v):
        self.__dict__[k] = v


class Phase(Obj):
    def __init__(self, nome, g):
        super().__init__(nome, g)
        self.__dict__["Deform"] = Obj("Deform")
        self.__dict__["Reached"] = Obj("Reached")
        self.Reached.SumMsf = Val(None)
        self.Reached.CurrentStep = Val(0)


class Global:
    def __init__(self):
        self.reset()

    def reset(self):
        self.SoilContour = Obj("SoilContour")
        self.SoilContour.initializerectangular = lambda *a: None
        self.Project = Obj("Project")
        self.InitialPhase = Phase("InitialPhase", self)
        self.Phases = [self.InitialPhase]
        self.Soils, self.mats = [], []
        self.Water = Obj("Water")
        self.Water.GlobalWaterLevel = {}
        self.wl = None

    def setproperties(self, *a):
        pass

    def soilmat(self):
        m = Obj(f"Material_{len(self.mats) + 1}")
        self.mats.append(m)
        return m

    def gotostructures(self): pass
    def gotoflow(self): pass
    def gotomesh(self): pass
    def gotostages(self): pass

    def polygon(self, *pts):
        assert len(pts) >= 3
        s = Obj(f"Soil_{len(self.Soils) + 1}")
        self.Soils.append(s)
        return [Obj(f"Polygon_{len(self.Soils)}"), s]

    def waterlevel(self, *pts):
        self.wl = Obj("UserWaterLevel_1")
        return self.wl

    def mesh(self, f=None):
        return "ok"

    def phase(self, prev):
        ph = Phase(f"Phase_{len(self.Phases)}", self)
        self.Phases.append(ph)
        return ph

    def calculate(self):
        # FS de Taylor aproximado a partir do material da 1.ª camada (só para teste)
        m = self.Soils[0].Material
        ph = self.Phases[-1]
        assert ph.DeformCalcType == "Safety"
        fs = math.tan(math.radians(m.phi)) / 0.6 + m.cRef / 60.0
        if fs < 1.0:      # imita a fase inicial sem equilíbrio
            fs = 0.0
        ph.Reached.SumMsf = Val(round(fs, 4))
        ph.Reached.CurrentStep = Val(42)
        ph.CalculationResult = Val("OK")

    def save(self, caminho):
        open(caminho, "w").write("falso")

    def view(self, ph):
        raise RuntimeError("Output indisponível no falso")


_G = Global()


class Server:
    def new(self):
        _G.reset()

    def save(self, caminho):
        open(caminho, "w").write("falso")


def new_server(host="localhost", port=10000, password=None):
    assert password, "senha obrigatória"
    return Server(), _G
