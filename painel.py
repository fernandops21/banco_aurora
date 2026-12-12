"""Painel interno (não é para o cliente): fila de atendimento, KPIs e avaliação do gabarito.

Fica no mesmo app do chat, acessível em `?painel=1`, protegido pela senha PAINEL_SENHA
(nos secrets do Streamlit ou variável de ambiente). Sem a senha configurada, o painel não abre.
"""
import hmac
import os
from pathlib import Path

import streamlit as st

import db
from avaliacao import avaliar
from llm import chave_api, criar_chat
from rag import BM25, load_base

ROOT = Path(__file__).parent
TOP_K = int(os.getenv("RAG_TOP_K", "4"))
LIMIAR = float(os.getenv("RAG_LIMIAR", "1.0"))
N_TROCAS = int(os.getenv("HISTORICO_TROCAS", "5"))


def _senha_configurada():
    try:
        valor = st.secrets.get("PAINEL_SENHA")
    except Exception:  # sem secrets.toml
        valor = None
    return valor or os.getenv("PAINEL_SENHA")


@st.cache_resource
def carregar():
    kb, gab = load_base(str(ROOT / "base_banco_aurora.xlsx"))
    return BM25(kb), gab.to_dict("records")


def pct(parte, total):
    return f"{100 * parte / total:.1f}%" if total else "—"


def tempo(seg):
    if seg is None:
        return "—"
    m, s = divmod(int(seg), 60)
    return f"{m}min {s:02d}s"


def _portao():
    """Pede a senha do painel. Retorna True quando liberado."""
    senha = _senha_configurada()
    if not senha:
        st.error("Painel desativado: configure PAINEL_SENHA nos Secrets do app.")
        return False
    if st.session_state.get("painel_ok"):
        return True
    with st.form("login_painel"):
        digitada = st.text_input("Senha do painel", type="password")
        if st.form_submit_button("Entrar"):
            if hmac.compare_digest(digitada.encode(), senha.encode()):
                st.session_state.painel_ok = True
                st.rerun()
            st.error("Senha incorreta.")
    return False


def render():
    if not _portao():
        return

    indice, gabarito = carregar()
    chave = chave_api()
    chat = criar_chat(chave) if chave else None

    st.title("Painel interno")
    aba_fila, aba_kpi, aba_aval = st.tabs(["Fila de atendimento", "KPIs", "Avaliação do gabarito"])

    with aba_fila:
        st.subheader("Transbordos aguardando atendente")
        fila = db.fila()
        if not fila:
            st.info("Nenhum transbordo pendente.")
        for t in fila:
            with st.container(border=True):
                st.markdown(f"**Conversa {t['conversa_id']}** · motivo: `{t['motivo']}` · origem: `{t['origem']}`")
                st.write(t["resumo"])
                with st.expander("Histórico mascarado"):
                    for h in db.historico_mascarado(t["conversa_id"]):
                        st.write(f"**{h['papel']}:** {h['texto_mascarado']}")
                c1, c2 = st.columns(2)
                if t["assumido_em"] is None:
                    if c1.button("Assumir", key=f"as{t['conversa_id']}"):
                        db.assumir(t["conversa_id"])
                        st.rerun()
                else:
                    c1.caption("Em atendimento")
                if c2.button("Concluir atendimento", key=f"co{t['conversa_id']}"):
                    db.concluir_transbordo(t["conversa_id"])
                    st.rerun()

    with aba_kpi:
        k = db.kpis()
        st.subheader("Indicadores")
        c = st.columns(4)
        c[0].metric("Taxa de transbordo", pct(k["transbordos"], k["total"]), f"{k['transbordos']} de {k['total']} atendimentos")
        c[1].metric("TMA · resolvidas pelo bot", tempo(k["tma_bot"]), f"n = {k['n_bot']}")
        c[2].metric("TMA · com transbordo", tempo(k["tma_transbordo"]), f"n = {k['n_transbordo']}")
        c[3].metric("CSAT médio", f"{k['csat']:.2f} / 5" if k["csat"] else "—", f"n = {k['n_csat']}")

        st.markdown("**Transbordos por motivo e origem**")
        if k["motivos"]:
            st.dataframe(k["motivos"], hide_index=True)
        else:
            st.caption("Nenhum transbordo registrado.")

        st.markdown("**Acurácia em produção (👍 / respostas avaliadas)**")
        st.write(f"Acurácia: **{pct(k['positivas'], k['avaliadas'])}** (n = {k['avaliadas']})")
        st.write(f"Taxa de avaliação (avaliadas / total de respostas): **{pct(k['avaliadas'], k['respostas'])}** "
                 f"(n = {k['respostas']})")

        if st.button("Zerar métricas"):
            db.zerar()
            st.rerun()

    with aba_aval:
        st.subheader("Avaliação contra o gabarito (40 perguntas)")
        st.caption("Usa o mesmo fluxo do chat, sem registrar nada nos KPIs. Gasta chamadas do LLM.")
        if st.button("Rodar avaliação", type="primary", disabled=chat is None):
            with st.spinner("Respondendo e julgando as 40 perguntas..."):
                st.session_state.aval = avaliar(gabarito, indice, chat, top_k=TOP_K, limiar=LIMIAR, n_trocas=N_TROCAS)
        res = st.session_state.get("aval")
        if res:
            m = res["metricas"]
            cols = st.columns(5)
            for col, (nome, key) in zip(cols, [("Acerto", "acerto"), ("Citação", "citacao"), ("Vigência", "vigencia"),
                                               ("Recusa", "recusa"), ("Recall da busca", "recall")]):
                t = m[key]
                col.metric(nome, pct(t["acertos"], t["n"]), f"{t['acertos']} de {t['n']}")
            erradas = [i for i in res["itens"] if i["ok"] is False or
                       (i["esperado"] and i["esperado"] not in i["fontes"]) or (not i["esperado"] and i["acao"] == "responder")]
            st.markdown(f"**Perguntas com erro ({len(erradas)})**")
            st.dataframe([{
                "ID": i["id"], "Pergunta": i["pergunta"], "Esperado": i["esperado"] or "fora da base",
                "Fontes do bot": ", ".join(i["fontes"]) or "—", "Ação": i["acao"],
                "Recuperou": "sim" if i["esperado"] in i["recuperados"] else ("n/a" if not i["esperado"] else "não"),
                "Juiz": i["why"],
            } for i in erradas], hide_index=True, use_container_width=True)
        if chat is None:
            st.warning("Configure LLM_API_KEY para rodar a avaliação.")
