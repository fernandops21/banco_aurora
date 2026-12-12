"""Fluxo de uma mensagem: mascaramento, reescrita, busca, geração JSON e ação.

O LLM é injetado como função `chat(messages, json_mode) -> str`, para manter
este módulo testável sem API.
"""
import json
import re
from pathlib import Path
from typing import Callable, Literal, Optional

from pydantic import BaseModel, ValidationError

from mascaramento import mascarar
from rag import fmt_rule

PROMPT_PATH = Path(__file__).parent / "prompts" / "sistema.md"
MSG_SEM_BASE = ("Não encontrei essa informação na minha base. "
                "Quer que eu te transfira para um atendente?")

Acao = Literal["responder", "oferecer_transbordo", "transbordar"]
Motivo = Literal["pedido_cliente", "sem_resposta_na_base", "dados_da_conta", "frustracao"]


class Fonte(BaseModel):
    id_regra: str
    fonte_normativa: str


class Resposta(BaseModel):
    resposta: str
    fontes: list[Fonte] = []
    acao: Acao
    motivo: Optional[Motivo] = None


def carregar_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _extrair_json(texto: str) -> Resposta:
    m = re.search(r"\{.*\}", texto or "", re.S)
    if not m:
        raise ValueError("sem JSON na resposta")
    return Resposta.model_validate_json(m.group(0))


def reescrever(pergunta: str, historico: list[dict], chat: Callable) -> str:
    """Transforma pergunta de acompanhamento em pergunta completa (ex.: 'e no Black?')."""
    if not historico:
        return pergunta
    msgs = [{"role": "system", "content":
             "Reescreva a última pergunta do cliente como uma pergunta completa e autocontida, "
             "usando o histórico. Se ela já estiver completa, devolva igual. Responda só com a pergunta."}]
    msgs += [{"role": m["role"], "content": m["content"]} for m in historico[-4:]]
    msgs.append({"role": "user", "content": pergunta})
    try:
        out = chat(msgs, False).strip().strip('"')
        return out or pergunta
    except Exception:
        return pergunta


def responder(pergunta: str, historico: list[dict], indice, chat: Callable,
              top_k: int = 4, limiar: float = 0.0, n_trocas: int = 5):
    """Devolve (Resposta, trechos usados). `historico` = [{'role','content'}, ...]."""
    pergunta = mascarar(pergunta)
    historico = [{"role": m["role"], "content": mascarar(m["content"])} for m in historico]

    consulta = mascarar(reescrever(pergunta, historico, chat))
    hits = indice.search(consulta, k=top_k, limiar=limiar)
    ids_validos = {r["ID"] for _, r in hits}

    trechos = "\n".join(fmt_rule(r) for _, r in hits) or "(nenhum trecho relevante)"
    msgs = [{"role": "system", "content": carregar_prompt()}]
    msgs += historico[-2 * n_trocas:]
    msgs.append({"role": "user", "content": f"TRECHOS DA BASE:\n{trechos}\n\nPERGUNTA DO CLIENTE: {pergunta}"})

    resp = None
    for _ in range(2):  # uma nova tentativa se o JSON vier inválido
        try:
            resp = _extrair_json(chat(msgs, True))
            break
        except (ValueError, ValidationError):
            resp = None
    if resp is None:
        return Resposta(resposta=MSG_SEM_BASE, fontes=[], acao="oferecer_transbordo",
                        motivo="sem_resposta_na_base"), hits

    # Sem trecho relevante, nunca responder como se soubesse.
    if not hits and resp.acao == "responder":
        resp = Resposta(resposta=MSG_SEM_BASE, fontes=[], acao="oferecer_transbordo",
                        motivo="sem_resposta_na_base")
    # Só aceita fontes que existem nos trechos enviados.
    resp.fontes = [f for f in resp.fontes if f.id_regra in ids_validos]
    if resp.acao == "responder":
        resp.motivo = None
    return resp, hits


def resumo_transbordo(motivo: str, perguntas: list[str], regras: list[str]) -> str:
    """Resumo com modelo fixo, já mascarado, para o atendente não pedir a dúvida de novo."""
    return (f"Motivo: {motivo}. "
            f"Perguntas do cliente (mascaradas): {' | '.join(perguntas) or '—'}. "
            f"Regras já mostradas: {', '.join(dict.fromkeys(regras)) or 'nenhuma'}.")
