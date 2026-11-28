"""Automação do PLAXIS 2D (2024.2) com Python: modelos de solo 2D, fase Safety e leitura do FS."""
from .talude import ErroPlaxis, Plaxis2D, definir, opcional, tentar

__all__ = ["Plaxis2D", "ErroPlaxis", "tentar", "opcional", "definir"]
__version__ = "0.1.0"
