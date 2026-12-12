"""Mascaramento de dados pessoais: CPF, cartão, telefone e e-mail.

Roda antes de qualquer outro passo: a busca, o modelo, o histórico e os
registros recebem só o texto mascarado.
"""
import re

# Ordem importa: e-mail e telefone com +55 primeiro; cartão antes de CPF/telefone.
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_TEL_INTERNACIONAL = re.compile(r"\+55[ -]?(?:\(?\d{2}\)?[ -]?)?9?\d{4}[ -]?\d{4}(?!\d)")
_CARTAO = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")  # 13 a 19 dígitos
_CPF = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
_TELEFONE = re.compile(r"(?<!\d)(?:\(?\d{2}\)?[ -]?)?9?\d{4}[ -]?\d{4}(?!\d)")


def mascarar(texto: str) -> str:
    """Troca e-mail, telefone, cartão e CPF por [EMAIL], [TELEFONE], [CARTAO] e [CPF]."""
    texto = str(texto or "")
    texto = _EMAIL.sub("[EMAIL]", texto)
    texto = _TEL_INTERNACIONAL.sub("[TELEFONE]", texto)
    texto = _CARTAO.sub("[CARTAO]", texto)
    texto = _CPF.sub("[CPF]", texto)
    texto = _TELEFONE.sub("[TELEFONE]", texto)
    return texto
