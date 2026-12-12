"""Vorcarlos · Assistente de tarifas e regras do Banco Aurora (app do cliente).

Chat com o cliente: resposta em JSON, fonte, 👍/👎, transbordo fictício com resumo
e encerramento com nota (CSAT). KPIs e avaliação ficam no painel separado (painel_view.py, página /painel).
"""
import base64
import os
import random
import re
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

def asset(name):
    """Acha a imagem em assets/ ou na raiz do repositório."""
    for p in (ROOT / "assets" / name, ROOT / name):
        if p.exists():
            return p
    return None


def b64(name):
    f = asset(name)
    return base64.b64encode(f.read_bytes()).decode() if f else ""


AVATAR = str(asset("avatar.jpg")) if asset("avatar.jpg") else "🌅"
st.set_page_config(page_title="Vorcarlos · Banco Aurora", page_icon=AVATAR, layout="wide")

st.markdown("<style>[data-testid='stSidebarNav'] { display: none; }</style>", unsafe_allow_html=True)

st.markdown("""
<style>
:root { --hot:#f6862a; --ink:#2b1a0d; --mut:#7a5640; }
.stApp { background:#fff6ee; }
[data-testid="stHeader"] { background:transparent; }
.block-container { padding-top:1.2rem; max-width:1180px; }
[data-testid="stBottomBlockContainer"] { max-width:1020px !important; margin:0 auto !important; padding-left:0 !important; padding-right:0 !important; }
h1,h2,h3 { color:var(--ink); }
.hero { display:grid; grid-template-columns:minmax(0,1fr) clamp(140px,28vw,320px); align-items:end; gap:24px;
        background:#fff; border-bottom:4px solid var(--hot); border-radius:18px 18px 0 0; padding:24px 28px 0; overflow:hidden; }
.hero .logo { height:30px; margin-bottom:18px; }
.hero h1 { font-size:clamp(30px,4.5vw,48px); line-height:1.05; margin:0 0 8px; font-weight:800; }
.hero p { color:var(--mut); margin:0 0 28px; max-width:60ch; }
.stage { position:relative; width:100%; aspect-ratio:520/600; }
.disc { position:absolute; left:-8%; right:-8%; bottom:-38%; aspect-ratio:1; border-radius:50%;
        background:radial-gradient(circle at 50% 45%,#ffb46b,#f6862a 62%); }
.stage img { position:absolute; left:0; bottom:0; width:100%; filter:drop-shadow(0 10px 18px rgba(43,26,13,.25)); }
.stButton>button[kind="primary"] { background:var(--hot); border-color:var(--hot); color:var(--ink); font-weight:600; }
@media(max-width:640px) { .hero { grid-template-columns:minmax(0,1fr) 120px; padding:18px 16px 0; } }
</style>
<div class="hero">
  <div><img class="logo" src="data:image/png;base64,{logo}" alt="Banco Aurora">
    <h1>Vorcarlos</h1>
    <p>Assistente de tarifas e regras do Banco Aurora. Respondo com base nas regras vigentes e sempre cito a regra usada. Dados 100% fictícios.</p></div>
  <div class="stage"><div class="disc"></div><img src="data:image/webp;base64,{ceo}" alt="Vorcarlos, CEO do Banco Aurora"></div>
</div>
""".replace("{logo}", b64("logo.png")).replace("{ceo}", b64("ceo.webp")), unsafe_allow_html=True)


@st.cache_resource
def carregar_indice():
    kb, _ = load_base(str(ROOT / "base_banco_aurora.xlsx"))
    return BM25(kb)


def _reset():
    st.session_state.update(conv_id=None, msgs=[], transferida=False, perguntas=[], regras=[], encerrando=False,
                           pendente=False, oferta_pendente=False)


# Intenções reconhecidas no texto do cliente (sem botões)
RE_ATENDENTE = re.compile(r"(falar|quero|preciso|passa|transfere|transferir|chamar|conversar)\b.*\b(atendente|atendimento|humano|pessoa|gente)\b"
                          r"|^\s*atendente\s*[.!?]*\s*$", re.I)
RE_ENCERRAR = re.compile(r"^\s*(encerrar|encerrar atendimento|finalizar|sair)\s*[.!?]*\s*$", re.I)
RE_SIM = re.compile(r"^\s*(sim|s|claro|pode|pode sim|quero|ok|aceito|isso)\s*[.!?]*\s*$", re.I)
MSG_OFERTA = ("Não tenho essa informação com segurança na nossa base. Quer falar com um atendente? "
              "Responda **sim** ou digite **falar com atendente**.")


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
    st.session_state.posicao_fila = random.randint(2, 6)  # fictício: só para demonstração
    st.session_state.mostrar_fila = True


@st.dialog("Fila de atendimento")
def _popup_fila():
    pos = st.session_state.get("posicao_fila", 3)
    st.markdown(f"Você é o **{pos}º** da fila.")
    st.caption(f"Tempo estimado: cerca de {pos * 2} minutos. Dados fictícios, só para demonstração.")
    if st.button("Entendi"):
        st.rerun()


def _avaliar(indice_msg: int, valor: int):
    m = st.session_state.msgs[indice_msg]
    m["fb"] = valor
    db.registrar_feedback(m["id"], valor)
    if valor < 0:
        st.session_state.msgs.append({
            "role": "assistant", "content": "Sinto muito que a resposta não tenha ajudado. " + MSG_OFERTA,
            "id": None, "fb": None, "sistema": True})
        st.session_state.oferta_pendente = True


def _iniciar_encerramento():
    """Pede a nota de 1 a 5 estrelas. Usado pelo botão e pelo texto 'encerrar'."""
    if st.session_state.encerrando:
        return
    st.session_state.encerrando = True
    st.session_state.msgs.append({"role": "assistant", "content": "Antes de encerrar, como você avalia este atendimento? "
                                  "Escolha de 1 a 5 estrelas abaixo.", "id": None, "fb": None, "sistema": True})


def _salvar_nota(n: int):
    if st.session_state.conv_id:
        db.encerrar_conversa(st.session_state.conv_id, n)
    _reset()
    st.session_state.msgs.append({"role": "assistant", "content": SAUDACAO, "id": None, "fb": None, "sistema": True})
    st.toast(f"Obrigado! Nota {n} registrada.")


def _enviar(texto: str):
    """Registra a pergunta do cliente. Trata encerrar/transbordo por texto; o resto vai para o modelo na próxima execução."""
    conv_id = _garantir_conversa()
    masked = mascarar(texto)
    st.session_state.msgs.append({"role": "user", "content": masked, "id": None, "fb": None})
    db.registrar_mensagem(conv_id, "cliente", masked)
    st.session_state.perguntas.append(masked)

    if RE_ENCERRAR.match(masked):
        _iniciar_encerramento()
        return
    if RE_ATENDENTE.search(masked) or (st.session_state.oferta_pendente and RE_SIM.match(masked)):
        st.session_state.oferta_pendente = False
        _transferir("pedido_cliente", "cliente")
        return
    st.session_state.oferta_pendente = False
    st.session_state.pendente = True


def _responder():
    conv_id = _garantir_conversa()
    masked = st.session_state.msgs[-1]["content"]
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
        st.session_state.msgs.append({"role": "assistant", "content": MSG_OFERTA, "id": None, "fb": None, "sistema": True})
        st.session_state.oferta_pendente = True


if chat is None:
    st.error("Falta a chave do modelo (LLM_API_KEY). Configure nos secrets do app.")

_, col_encerrar = st.columns([3, 1])
col_encerrar.button("Encerrar atendimento", key="btn_encerrar", use_container_width=True,
                    disabled=st.session_state.encerrando, on_click=_iniciar_encerramento)

box = st.container(height=480, border=True)
with box:
    for i, m in enumerate(st.session_state.msgs):
        with st.chat_message(m["role"], avatar=AVATAR if m["role"] == "assistant" else None):
            st.markdown(m["content"])
            if m.get("fontes"):
                with st.expander("Fonte"):
                    for f in m["fontes"]:
                        st.write(f"**{f['id_regra']}** · {f['fonte_normativa']}")
            if m["role"] == "assistant" and m.get("id") and m.get("fb") is None:
                c1, c2, _ = st.columns([1, 1, 6])
                c1.button("👍", key=f"up{i}", on_click=_avaliar, args=(i, 1))
                c2.button("👎", key=f"down{i}", on_click=_avaliar, args=(i, -1))
    if st.session_state.get("pendente"):
        with st.chat_message("assistant", avatar=AVATAR):
            with st.spinner("Consultando a base..."):
                _responder()
        st.session_state.pendente = False
        st.rerun()

if st.session_state.get("mostrar_fila"):
    st.session_state.mostrar_fila = False
    _popup_fila()

if st.session_state.encerrando:
    st.markdown("**Como você avalia este atendimento?** (1 = muito ruim, 5 = muito bom)")
    notas = st.columns(5)
    for n, col in enumerate(notas, 1):
        col.button("⭐" * n, key=f"nota{n}", help=f"Nota {n} de 5", use_container_width=True,
                   on_click=_salvar_nota, args=(n,))

if st.session_state.transferida:
    st.info("Você está na fila de atendimento com uma pessoa.")
else:
    pergunta = st.chat_input("Digite sua dúvida sobre tarifas e regras")
    if pergunta:
        if chat is None:
            st.stop()
        _enviar(pergunta)
        st.rerun()
