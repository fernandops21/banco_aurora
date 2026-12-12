"""Painel interno (não é para o cliente): fila de atendimento, KPIs e avaliação do gabarito.

Fica no mesmo app do chat, acessível em `/painel`, protegido pela senha PAINEL_SENHA
(nos secrets do Streamlit ou variável de ambiente). Sem a senha configurada, o painel não abre.
"""
import hmac
import json
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import db
from avaliacao import avaliar, carregar as carregar_avaliacao, salvar as salvar_avaliacao
from llm import chave_api, criar_chat
from rag import BM25, load_base

ROOT = Path(__file__).parent
ARQUIVO_AVALIACAO = ROOT / "avaliacao_resultado.json"  # gerado por gerar_avaliacao.py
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


NOMES_MOTIVO = {"pedido_cliente": "Pedido do cliente", "dados_da_conta": "Dados da conta",
                "frustracao": "Frustração", "sem_resposta_na_base": "Sem resposta na base"}
NOMES_ORIGEM = {"cliente": "Cliente pediu", "bot": "Bot decidiu"}


def _barras(df, campo, nomes, cor):
    """Barras horizontais com nome legível e valor ao lado de cada barra."""
    dados = df.groupby(campo, as_index=False)["n"].sum()
    dados["nome"] = dados[campo].map(lambda x: nomes.get(x, x))
    base = alt.Chart(dados).encode(
        y=alt.Y("nome:N", sort="-x", title=None, axis=alt.Axis(labelFontSize=15, labelLimit=300, labelPadding=8)),
        x=alt.X("n:Q", title=None, axis=alt.Axis(labelFontSize=13, grid=True, tickMinStep=1)))
    barras = base.mark_bar(color=cor, cornerRadiusEnd=4, size=28)
    valores = base.mark_text(align="left", dx=6, fontSize=15, fontWeight="bold", color="#2b1a0d").encode(text="n:Q")
    return (barras + valores).properties(height=max(140, 60 * len(dados)))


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
        topo = st.columns([4, 2, 2])
        topo[0].subheader("Indicadores")
        if topo[1].button("Gerar dados fictícios"):
            db.gerar_demo()
            st.rerun()
        if topo[2].button("Zerar métricas"):
            db.zerar()
            st.rerun()
        st.caption("'Gerar dados fictícios' adiciona 60 atendimentos de exemplo. 'Zerar métricas' apaga tudo.")

        c = st.columns(4)
        c[0].metric("Atendimentos", k["total"])
        c[1].metric("Taxa de transbordo", pct(k["transbordos"], k["total"]), f"{k['transbordos']} transbordos")
        c[2].metric("CSAT médio", f"{k['csat']:.1f} / 5" if k["csat"] else "—", f"n = {k['n_csat']}")
        c[3].metric("Acurácia (👍)", pct(k["positivas"], k["avaliadas"]), f"n = {k['avaliadas']}")

        c = st.columns(3)
        c[0].metric("TMA · resolvidas pelo bot", tempo(k["tma_bot"]), f"n = {k['n_bot']}")
        c[1].metric("TMA · com transbordo", tempo(k["tma_transbordo"]), f"n = {k['n_transbordo']}")
        c[2].metric("Taxa de avaliação", pct(k["avaliadas"], k["respostas"]), f"{k['avaliadas']} de {k['respostas']} respostas")

        if k["motivos"]:
            df = pd.DataFrame(k["motivos"])
            g = st.columns(2)
            with g[0].container(border=True):
                st.markdown("#### Transbordos por motivo")
                st.altair_chart(_barras(df, "motivo", NOMES_MOTIVO, "#f6862a"), use_container_width=True)
            with g[1].container(border=True):
                st.markdown("#### Transbordos por origem")
                st.altair_chart(_barras(df, "origem", NOMES_ORIGEM, "#2b1a0d"), use_container_width=True)
        else:
            st.info("Nenhum transbordo registrado ainda. Use 'Gerar dados fictícios' para ver os gráficos.")

    with aba_aval:
        st.subheader("Avaliação contra o gabarito (40 perguntas)")
        st.caption("Usa o mesmo fluxo do chat, sem registrar nada nos KPIs. Gasta chamadas do LLM.")
        if st.button("Rodar avaliação", type="primary", disabled=chat is None):
            barra = st.progress(0, text="Respondendo as perguntas...")
            st.session_state.aval = avaliar(
                gabarito, indice, chat, top_k=TOP_K, limiar=LIMIAR, n_trocas=N_TROCAS,
                progresso=lambda f, t: barra.progress(f / t, text=f"Respondendo {f} de {t}..."))
            barra.empty()
            try:  # no Streamlit Cloud o arquivo some quando o app reinicia; o botão de baixar garante a cópia
                salvar_avaliacao(st.session_state.aval, ARQUIVO_AVALIACAO)
            except OSError:
                pass
        res = st.session_state.get("aval")
        if res is None:
            res = carregar_avaliacao(ARQUIVO_AVALIACAO)
            if res:
                st.caption(f"Último resultado salvo em {res.get('gerado_em', '?')}.")
        if res:
            st.download_button("Baixar resultado (JSON)", data=json.dumps(res, ensure_ascii=False, indent=1),
                               file_name="avaliacao_resultado.json", mime="application/json")
            m = res["metricas"]
            cols = st.columns(5)
            for col, (nome, key) in zip(cols, [("Acerto", "acerto"), ("Citação", "citacao"), ("Vigência", "vigencia"),
                                               ("Recusa", "recusa"), ("Recall da busca", "recall")]):
                t = m[key]
                col.metric(nome, pct(t["acertos"], t["n"]), f"{t['acertos']} de {t['n']}")
            with st.expander("O que significa cada métrica"):
                st.markdown(
                    "- **Acerto:** % de respostas que o juiz (outra checagem do modelo) considerou corretas em relação ao gabarito.\n"
                    "- **Citação:** nas perguntas com uma regra certa esperada, % em que o bot citou essa regra nas fontes.\n"
                    "- **Vigência:** nas perguntas marcadas como 'Ambígua' (regra antiga e nova podem confundir), % em que o bot usou a regra vigente.\n"
                    "- **Recusa:** nas perguntas fora da base, % em que o bot não inventou resposta e recusou ou ofereceu atendente.\n"
                    "- **Recall da busca:** % em que a regra certa apareceu entre os trechos encontrados pela busca, antes de o modelo responder. "
                    "Se está alto e ainda há erro, o problema está na resposta do modelo, não na busca.")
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
