"""Automação do PLAXIS 2D (2024.2) com Python: modelos de solo 2D, fase Safety e leitura do FS."""
from .talude import ErroPlaxis, Plaxis2D, definir, opcional, tentar
from .vigia import Vigia, fechar_erros

__all__ = ["Plaxis2D", "ErroPlaxis", "tentar", "opcional", "definir", "Vigia", "fechar_erros"]
__version__ = "0.2.0"
