# plaxis2d-automacao

Automação do **PLAXIS 2D 2024.2** com Python: monta um modelo 2D de solo a partir de polígonos,
roda **Gravity loading → Safety** (redução φ-c) e devolve o fator de segurança (ΣMsf).
É o motor de elementos finitos do [dados-sim-estab-taludes](https://github.com/victortlacerda/dados-sim-estab-taludes),
o banco sintético que compara equilíbrio limite (Slide) com elementos finitos em taludes.

```python
from plaxis2d import Plaxis2D

modelo = {"largura": 45, "altura": 25,
          "regioes": [{"material": "solo", "pts": [(0, 0), (45, 0), (45, 25), (30, 25), (20, 15), (0, 15)]}],
          "nivel_agua": [(0, 15), (20, 15), (40, 20), (45, 20)],          # [] = seco
          "materiais": {"solo": {"gamma": 18, "gamma_sat": 20, "E": 30000, "nu": 0.3, "c": 10, "phi": 30}}}

r = Plaxis2D(10000, senha).rodar(modelo, "psi0")   # "psiphi" = fluxo associado (ψ = φ)
print(r["FS"])
```

## O que o script faz

| Etapa | Comando |
|---|---|
| Projeto | Plane strain, elementos de 15 nós, unidades kN, m, dia |
| Solo | `soilmat()` Mohr-Coulomb drenado; um `polygon()` por região, com o material atribuído |
| Água | `waterlevel()` no modo Flow conditions, definido como NA global da fase inicial |
| Malha | `mesh(0.035)` (fina; ajustável) |
| Fases | Initial = Gravity loading (terreno inclinado, não K0) → Phase_1 = Safety, deslocamentos zerados |
| Resultado | `Phase_1.Reached.SumMsf`, tempo de cálculo e log das grafias da API usadas |

## Validado no PLAXIS 2D 2024.2 (o que a API não avisa)

- **Use `setproperties`, não atribuição direta.** `mat.Eref = 30000` (grafia errada) não dá erro:
  cria um atributo Python local e o material vai para o cálculo com ERef = 0. O PLAXIS então recusa
  com "Invalid material". As grafias certas são `ERef` e `cRef`. O módulo usa `setproperties` primeiro,
  porque ele recusa nome errado, e só aceita atribuição direta se o proxy devolver um objeto com `.value`.
- **`SoilModel` = 2** é Mohr-Coulomb.
- **`MaxSteps` só pode ser alterado** depois de `Deform.UseDefaultIterationParams = False`.
- **Taludes com FS < 1:** a fase inicial (Gravity loading) não encontra equilíbrio e a fase Safety
  devolve ΣMsf = 0. O módulo então refaz o caso com a resistência majorada por um fator F
  (c′ · F e tan φ′ · F; F = 2, 4 e 8, nessa ordem) só para a fase inicial ficar estável, e devolve
  FS = ΣMsf / F. Vale porque a fase Safety reduz c′ e tan φ′ na mesma proporção. O fator usado fica
  em `fator_inicial`. ψ continua igual ao φ′ original: o PLAXIS limita ψ ao φ′ reduzido, então o
  mecanismo na ruptura é o mesmo.
- **Taludes muito resistentes (FS de 8 a 11) são lentos:** com o incremento inicial de Msf padrão
  (0,1), a fase Safety leva centenas de passos para chegar a ΣMsf ≈ 10 (observado: 490 s a 2.900 s
  por caso). `rodar(..., msf_inc=0.5)` aumenta o incremento inicial; o PLAXIS ajusta o passo depois,
  então o FS final não depende dele.
- **Coesão mínima de 0,1 kPa** no lugar de c = 0, para estabilidade numérica (mesmo valor usado no Slide).
- **O Output só abre projeto salvo.** `g_i.view(fase)` num projeto "(Untitled)" fica em
  "Starting Output" para sempre e trava o servidor de scripts. Por isso o campo de deformação
  só é extraído com `com_campo=True`, que salva o projeto antes de calcular.
- **"Failed to load project in Output":** o Input mostra essa janela modal quando o Output não
  consegue carregar o projeto, e fica parado até alguém clicar em OK (no lote, paradas de 5 a 12 h).
  Duas defesas: o projeto é salvo **de novo depois do cálculo**, antes do `view()`, para o Output achar
  os resultados no disco; e o `plaxis2d.Vigia` procura essa janela a cada 5 s e clica em OK. O vigia só
  age numa janela de título "Error", do processo do PLAXIS, com essa mensagem.
- **O PLAXIS pode ser reaberto já com o servidor ligado:**
  `Plaxis2DXInput.exe --AppServerPort=10000 --AppServerPassword=<senha>`.
  Ao abrir, ele mostra o aviso de licença, que precisa de um clique em Continue.
- O Python com o `plxscripting` é o da distribuição do PLAXIS:
  `C:\ProgramData\Seequent\PLAXIS Python Distribution V3\python\python.exe`.

## Testes

```bash
python testes/teste_fake.py      # sem PLAXIS: plxscripting falso em testes/fakes
```

Primeiros resultados reais (talude de 10 m a 15°, c ≈ 0, φ = 35°): seco, FS = 2,66
(talude infinito: tan φ / tan β = 2,61); com NA na meia altura, FS = 2,27 (ψ = 0) e 2,32 (ψ = φ).
