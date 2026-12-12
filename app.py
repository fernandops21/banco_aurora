"""Vorcarlos · Assistente de tarifas e regras do Banco Aurora (app do cliente).

Chat com o cliente: resposta em JSON, fonte, 👍/👎, transbordo fictício com resumo
e encerramento com nota (CSAT). KPIs e avaliação ficam no painel separado (painel.py).
"""
import os
from pathlib import Path

import streamlit as st

import db
from assistente import resumo_transbordo, responder
from llm import chave_api, criar_chat
from mascaramento import mascarar
from rag import BM25, load_base

ROOT = Path(__file__).parent
TOP_K = int(os.getenv("RAG_TOP_K", "4"))
LIMIAR = float(os.getenv("RAG_LIMIAR", "1.0"))  # score BM25 mínimo; ajustar com amostra fora do gabarito
N_TROCAS = int(os.getenv("HISTORICO_TROCAS", "5"))
SAUDACAO = ("Olá! Eu sou o Vorcarlos, assistente virtual de tarifas e regras do Banco Aurora. "
            "Posso explicar tarifas e regras de conta, cartão, Pix e crédito pessoal. Qual é a sua dúvida?")
MSG_TRANSBORDO = ("Você será atendido por uma pessoa. Já enviei um resumo da sua dúvida para o atendente, "
                  "para você não precisar repetir. Quando terminar, clique em 'Encerrar atendimento'.")

st.set_page_config(page_title="Vorcarlos · Banco Aurora", page_icon="🌅", layout="centered")


@st.cache_resource
def carregar_indice():
    kb, _ = load_base(str(ROOT / "base_banco_aurora.xlsx"))
    return BM25(kb)


def _reset():
    st.session_state.update(conv_id=None, msgs=[], transferida=False, perguntas=[], regras=[], encerrando=False)


if "msgs" not in st.session_state:
    _reset()
    st.session_state.msgs.append({"role": "assistant", "content": SAUDACAO, "id": None, "fb": None, "sistema": True})

indice = carregar_indice()
_chave = chave_api()
chat = criar_chat(_chave) if _chave else None


def _garantir_conversa():
    if st.session_state.conv_id is None:
        st.session_state.conv_id = db.iniciar_conversa()
    return st.session_state.conv_id


def _transferir(motivo: str, origem: str):
    if st.session_state.transferida:
        return
    conv_id = _garantir_conversa()
    resumo = resumo_transbordo(motivo, st.session_state.perguntas, st.session_state.regras)
    db.registrar_transbordo(conv_id, motivo, origem, resumo)
    st.session_state.transferida = True
    st.session_state.msgs.append({"role": "assistant", "content": MSG_TRANSBORDO, "id": None, "fb": None, "sistema": True})


def _avaliar(indice_msg: int, valor: int):
    m = st.session_state.msgs[indice_msg]
    m["fb"] = valor
    db.registrar_feedback(m["id"], valor)
    if valor < 0:
        st.session_state.msgs.append({
            "role": "assistant", "content": "Sinto muito que a resposta não tenha ajudado. "
                                            "Quer que eu te transfira para um atendente?",
            "id": None, "fb": None, "sistema": True, "oferta": True, "motivo": m.get("motivo")})


def _processar(texto: str):
    conv_id = _garantir_conversa()
    masked = mascarar(texto)
    st.session_state.msgs.append({"role": "user", "content": masked, "id": None, "fb": None})
    db.registrar_mensagem(conv_id, "cliente", masked)
    st.session_state.perguntas.append(masked)

    historico = [{"role": m["role"], "content": m["content"]} for m in st.session_state.msgs[:-1] if not m.get("sistema")]
    try:
        resp, _ = responder(masked, historico, indice, chat, top_k=TOP_K, limiar=LIMIAR, n_trocas=N_TROCAS)
    except Exception as e:
        resp = None
        erro = str(e)

    if resp is None:
        texto_resp, fontes, acao, motivo = f"Não consegui consultar a base agora ({erro}). Tente de novo.", [], None, None
    else:
        texto_resp = resp.resposta
        fontes = [f.model_dump() for f in resp.fontes]
        acao, motivo = resp.acao, resp.motivo

    mid = db.registrar_mensagem(conv_id, "assistente", texto_resp, fontes, acao, motivo)
    st.session_state.msgs.append({"role": "assistant", "content": texto_resp, "id": mid, "fb": None,
                                  "fontes": fontes, "acao": acao, "motivo": motivo})
    st.session_state.regras += [f["id_regra"] for f in fontes]

    if acao == "transbordar":
        origem = "cliente" if motivo == "pedido_cliente" else "bot"
        _transferir(motivo or "pedido_cliente", origem)
    elif acao == "oferecer_transbordo":
        st.session_state.msgs[-1]["oferta"] = True
        st.session_state.msgs[-1]["motivo"] = motivo or "sem_resposta_na_base"


st.title("Vorcarlos")
st.caption("Assistente de tarifas e regras · Banco Aurora · dados fictícios")

if chat is None:
    st.error("Falta a chave do modelo (LLM_API_KEY). Configure nos secrets do app.")

for i, m in enumerate(st.session_state.msgs):
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("fontes"):
            with st.expander("Fonte"):
                for f in m["fontes"]:
                    st.write(f"**{f['id_regra']}** · {f['fonte_normativa']}")
        if m["role"] == "assistant" and m.get("id") and m.get("fb") is None:
            c1, c2, _ = st.columns([1, 1, 6])
            c1.button("👍", key=f"up{i}", on_click=_avaliar, args=(i, 1))
            c2.button("👎", key=f"down{i}", on_click=_avaliar, args=(i, -1))
        if m.get("oferta") and not st.session_state.transferida:
            st.button("Sim, quero falar com um atendente", key=f"of{i}", type="primary",
                      on_click=_transferir, args=(m.get("motivo") or "sem_resposta_na_base", "cliente"))

botoes = st.columns(2)
if botoes[0].button("Falar com atendente", disabled=st.session_state.transferida):
    _transferir("pedido_cliente", "cliente")
    st.rerun()
if botoes[1].button("Encerrar atendimento"):
    st.session_state.encerrando = True

if st.session_state.encerrando:
    st.markdown("**Como você avalia este atendimento?** (1 = muito ruim, 5 = muito bom)")
    notas = st.columns(5)
    for n, col in enumerate(notas, 1):
        if col.button(str(n), key=f"nota{n}"):
            db.encerrar_conversa(st.session_state.conv_id, n) if st.session_state.conv_id else None
            _reset()
            st.rerun()

if st.session_state.transferida:
    st.info("Você está na fila de atendimento com uma pessoa.")
else:
    pergunta = st.chat_input("Digite sua dúvida sobre tarifas e regras")
    if pergunta:
        if chat is None:
            st.stop()
        _processar(pergunta)
        st.rerun()
