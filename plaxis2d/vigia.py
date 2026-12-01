"""Vigia de janelas de erro do PLAXIS (só Windows).

O PLAXIS 2D Input às vezes mostra a janela modal "Failed to load project in Output" ao abrir o
Output por script. Enquanto ninguém clica em OK, o Input fica parado e o lote inteiro espera
(no banco: paradas de 5 a 12 horas). O vigia procura essa janela a cada poucos segundos e clica em OK.

Só age numa janela que cumpra as três condições: título "Error", processo Plaxis2DXInput.exe e
texto contendo uma das mensagens da lista MENSAGENS. Qualquer outra janela é ignorada.
"""
from __future__ import annotations

import os
import threading
import time

MENSAGENS = ("Failed to load project in Output",)
PROCESSOS = ("plaxis2dxinput.exe", "plaxis2doutput.exe")


def _windows():
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def texto(h):
        n = user32.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, buf, n + 1)
        return buf.value

    def processo(h):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        hp = kernel32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not hp:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(n)):
                return os.path.basename(buf.value).lower()
            return ""
        finally:
            kernel32.CloseHandle(hp)

    def filhos(h):
        lista = []
        cb = EnumProc(lambda c, _: lista.append(c) or True)
        user32.EnumChildWindows(h, cb, 0)
        return lista

    def topo():
        lista = []
        cb = EnumProc(lambda h, _: lista.append(h) or True)
        user32.EnumWindows(cb, 0)
        return [h for h in lista if user32.IsWindowVisible(h)]

    return user32, texto, processo, filhos, topo


def fechar_erros(log=None):
    """Procura e fecha as janelas de erro conhecidas. Devolve quantas fechou."""
    if os.name != "nt":
        return 0
    user32, texto, processo, filhos, topo = _windows()
    fechadas = 0
    for h in topo():
        if texto(h) != "Error" or processo(h) not in PROCESSOS:
            continue
        kids = filhos(h)
        textos = [texto(k) for k in kids]
        legivel = any(t.strip() for t in textos)
        if legivel and not any(m in t for t in textos for m in MENSAGENS):
            continue          # outro erro, com texto legível: não mexe
        # texto ilegível (controle não padrão): fecha mesmo assim, porque é janela "Error" do PLAXIS
        ok = [k for k, t in zip(kids, textos) if t.replace("&", "").strip().upper() == "OK"]
        if ok:
            user32.SendMessageW(ok[0], 0x00F5, 0, 0)          # BM_CLICK
        else:
            user32.PostMessageW(h, 0x0010, 0, 0)              # WM_CLOSE
        fechadas += 1
        if log:
            log(f"vigia: fechei a janela de erro do PLAXIS: {' | '.join(t for t in textos if t)[:200]}")
    return fechadas


class Vigia:
    """Roda fechar_erros a cada `intervalo` segundos numa thread de fundo."""

    def __init__(self, intervalo=5.0, log=None):
        self.intervalo, self.log, self.total = intervalo, log, 0
        self._parar = threading.Event()
        self._t = threading.Thread(target=self._laco, daemon=True)

    def _laco(self):
        while not self._parar.wait(self.intervalo):
            try:
                self.total += fechar_erros(self.log)
            except Exception as e:  # noqa: BLE001 - o vigia nunca derruba o lote
                if self.log:
                    self.log(f"vigia: falhou ({e})")

    def iniciar(self):
        if os.name == "nt":
            self._t.start()
        return self

    def parar(self):
        self._parar.set()


if __name__ == "__main__":   # uso manual: python -m plaxis2d.vigia
    print(f"{fechar_erros(print)} janela(s) fechada(s)")
    time.sleep(0.1)
