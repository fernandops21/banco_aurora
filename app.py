"""Pergunte ao nosso CEO · Banco Aurora — POC de RAG em Streamlit.

LLM: qualquer API compatível com OpenAI. Padrão: Groq (plano gratuito).
Configure nos secrets do Streamlit Community Cloud (ou variáveis de ambiente):
  LLM_API_KEY   (secret)  chave da Groq: https://console.groq.com/keys
  LLM_BASE_URL  (opcional) padrão https://api.groq.com/openai/v1
  LLM_MODEL     (opcional) padrão llama-3.3-70b-versatile
"""
import base64
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import streamlit as st
from openai import OpenAI

from rag import BM25, fmt_rule, load_base

ROOT = Path(__file__).parent
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")


def _secret(name):
    try:
        return st.secrets.get(name)
    except Exception:  # sem secrets.toml
        return None


API_KEY = os.getenv("LLM_API_KEY") or _secret("LLM_API_KEY") or os.getenv("GROQ_API_KEY")

def asset(name):
    """Acha a imagem em assets/ ou na raiz do repositório (upload pelo site do GitHub costuma achatar pastas)."""
    for p in (ROOT / "assets" / name, ROOT / name):
        if p.exists():
            return p
    return None


st.set_page_config(page_title="Pergunte ao nosso CEO · Banco Aurora", page_icon=str(asset("avatar.jpg") or "🌅"), layout="wide")


# ---------------------------------------------------------------- dados
@st.cache_resource
def setup():
    kb, qs = load_base(str(ROOT / "base_banco_aurora.xlsx"))
    return kb, qs, BM25(kb)


kb, qs, index = setup()
client = OpenAI(api_key=API_KEY, base_url=BASE_URL) if API_KEY else None

SYSTEM = """Você é o Vorcarlos, CEO do Banco Aurora, respondendo em primeira pessoa às dúvidas dos atendentes sobre tarifas e regras. Tom próximo, confiante e informal, mas sempre preciso.
Regras obrigatórias:
- Responda SOMENTE com base nos TRECHOS DA BASE enviados junto com a pergunta. Não use conhecimento sobre bancos reais.
- Cite o ID da regra usada entre colchetes, ex.: [R003]. Pode citar mais de uma.
- Se os trechos não respondem a pergunta, diga que isso não consta na nossa base e peça para escalar para o supervisor, sem inventar valores e sem citar IDs. Não confunda produtos parecidos (ex.: rendimento do saldo não é CDB; seguro prestamista não é seguro de celular).
- Mencione condições e exceções que mudam a resposta (franquias, prazos, isenções).
- Seja direto: 1 a 3 frases, em português do Brasil."""


def build_messages(question, hits, history=()):
    ctx = "\n".join(fmt_rule(r) for _, r in hits) or "(nenhum trecho encontrado)"
    msgs = [{"role": "system", "content": SYSTEM}]
    msgs += [{"role": m["role"], "content": m["content"]} for m in list(history)[-4:]]
    msgs.append({"role": "user", "content": f"TRECHOS DA BASE:\n{ctx}\n\nPERGUNTA: {question}"})
    return msgs


def llm(messages, stream=False, temperature=0.1, retries=4):
    for i in range(retries):
        try:
            return client.chat.completions.create(model=MODEL, messages=messages, temperature=temperature, stream=stream)
        except Exception as e:  # limite do plano gratuito: espera e tenta de novo
            if "429" in str(e) and i < retries - 1:
                time.sleep(4 * (i + 1))
                continue
            raise


def cite_html(text):
    return re.sub(r"\[(R\d{3}(?:\s*,\s*R\d{3})*)\]",
                  lambda m: "".join(f'<span class="cite">{x}</span>' for x in re.split(r"\s*,\s*", m.group(1))),
                  text)


def b64(p):
    f = asset(Path(p).name)
    return base64.b64encode(f.read_bytes()).decode() if f else ""


# ---------------------------------------------------------------- visual
st.markdown(f"""
<style>
:root {{ --hot:#f6862a; --ink:#2b1a0d; --mut:#7a5640; --line:#f3d6bd; }}
.stApp {{ background:#fff6ee; }}
[data-testid="stHeader"] {{ background:transparent; }}
.block-container {{ padding-top:1.2rem; max-width:1180px; }}
h1,h2,h3 {{ color:var(--ink); }}
.hero {{ display:grid; grid-template-columns:minmax(0,1fr) clamp(140px,28vw,320px); align-items:end; gap:24px;
         background:#fff; border-bottom:4px solid var(--hot); border-radius:18px 18px 0 0; padding:24px 28px 0; overflow:hidden; }}
.hero .logo {{ height:30px; margin-bottom:18px; }}
.hero h1 {{ font-size:clamp(30px,4.5vw,48px); line-height:1.05; margin:0 0 8px; font-weight:800; }}
.hero p {{ color:var(--mut); margin:0 0 28px; max-width:60ch; }}
.stage {{ position:relative; width:100%; aspect-ratio:520/600; }}
.disc {{ position:absolute; left:-8%; right:-8%; bottom:-38%; aspect-ratio:1; border-radius:50%;
         background:radial-gradient(circle at 50% 45%,#ffb46b,#f6862a 62%); }}
.stage img {{ position:absolute; left:0; bottom:0; width:100%; filter:drop-shadow(0 10px 18px rgba(43,26,13,.25)); }}
.cite {{ display:inline-block; font-weight:700; font-size:13px; background:var(--hot); color:var(--ink); border-radius:6px; padding:0 6px; margin:0 1px; }}
.stButton>button[kind="primary"] {{ background:var(--hot); border-color:var(--hot); color:var(--ink); font-weight:600; }}
.stTabs [aria-selected="true"] {{ color:var(--ink); }}
.stTabs [data-baseweb="tab-highlight"] {{ background:var(--hot); }}
@media(max-width:640px) {{ .hero {{ grid-template-columns:minmax(0,1fr) 120px; padding:18px 16px 0; }} }}
</style>
<div class="hero">
  <div><img class="logo" src="data:image/png;base64,{b64('assets/logo.png')}" alt="Banco Aurora">
    <h1>Pergunte ao nosso CEO</h1>
    <p>Vorcarlos responde dúvidas de tarifas e regras com base nas {index.N} regras vigentes, sempre citando a regra. Dados 100% fictícios.</p></div>
  <div class="stage"><div class="disc"></div><img src="data:image/webp;base64,{b64('assets/ceo.webp')}" alt="Vorcarlos, CEO do Banco Aurora"></div>
</div>
""", unsafe_allow_html=True)

if not client:
    st.error("Falta a chave do modelo. No Streamlit Cloud, abra **Settings → Secrets** do app e adicione `LLM_API_KEY = \"sua-chave\"` com sua chave da Groq (console.groq.com/keys).")

AVATAR = str(asset("avatar.jpg")) if asset("avatar.jpg") else "🌅"
tab_chat, tab_eval, tab_base = st.tabs(["Chat", "Avaliação (40 perguntas)", "Base de conhecimento"])

# ---------------------------------------------------------------- chat
with tab_chat:
    if "hist" not in st.session_state:
        st.session_state.hist = []
    box = st.container(height=520)
    with box:
        if not st.session_state.hist:
            with st.chat_message("assistant", avatar=AVATAR):
                st.markdown("**Fala, time! Aqui é o Vorcarlos.** Manda a dúvida do cliente que eu te passo a regra certinha.")
        for m in st.session_state.hist:
            with st.chat_message(m["role"], avatar=AVATAR if m["role"] == "assistant" else None):
                st.markdown(cite_html(m["content"]) if m["role"] == "assistant" else m["content"], unsafe_allow_html=m["role"] == "assistant")
                if m.get("hits"):
                    with st.expander(f"Trechos consultados ({len(m['hits'])})"):
                        for s, rid, txt in m["hits"]:
                            st.caption(f"**{rid}** · score {s:.2f} — {txt}")

    sugestoes = ["Quantos saques grátis eu tenho por mês?", "Meu cartão quebrou. Pago a 2ª via?",
                 "Qual é meu limite de Pix à noite?", "Qual é a taxa do consignado do INSS?"]
    cols = st.columns(len(sugestoes))
    clicked = next((s for c, s in zip(cols, sugestoes) if c.button(s, use_container_width=True)), None)
    q = st.chat_input("Pergunte ao Vorcarlos… ex.: quanto custa uma TED?") or clicked

    if q and client:
        hist = st.session_state.hist
        hits = index.search(q)
        if not hits and hist:  # pergunta de continuação: usa a anterior como contexto da busca
            prev = next((m["content"] for m in reversed(hist) if m["role"] == "user"), "")
            hits = index.search(f"{q} {prev}")
        with box:
            with st.chat_message("user"):
                st.markdown(q)
            with st.chat_message("assistant", avatar=AVATAR):
                try:
                    stream = llm(build_messages(q, hits, [{"role": m["role"], "content": m["content"]} for m in hist]), stream=True)
                    answer = st.write_stream(c.choices[0].delta.content or "" for c in stream if c.choices)
                except Exception as e:
                    answer = None
                    st.error(f"Erro ao consultar o modelo: {e}")
        if answer:
            hist.append({"role": "user", "content": q})
            hist.append({"role": "assistant", "content": answer,
                         "hits": [(s, r["ID"], f"{r['Regra ou tarifa']}: {r['Valor']}. {r['Condição/exceção']}") for s, r in hits]})
            st.rerun()
    if st.session_state.hist and st.button("Limpar conversa"):
        st.session_state.hist = []
        st.rerun()

# ---------------------------------------------------------------- avaliação
with tab_eval:
    st.subheader("Avaliação contra o gabarito")
    rows = qs.to_dict("records")
    inbase = [r for r in rows if r["ID da regra"] != "—"]
    recall = {r["ID"]: any(h["ID"] == r["ID da regra"] for _, h in index.search(r["Pergunta do cliente"])) for r in inbase}
    old_id = {r["ID"]: (re.findall(r"R\d{3}", r["Observação para avaliação"]) or [None])[0] for r in rows if r["Dificuldade"] == "Ambígua"}

    if st.button("Rodar as 40 perguntas", type="primary", disabled=not client):
        prog = st.progress(0.0, text="Respondendo…")
        res = {}

        def answer(r):
            q = r["Pergunta do cliente"]
            try:
                return r["ID"], llm(build_messages(q, index.search(q))).choices[0].message.content
            except Exception as e:
                return r["ID"], f"ERRO: {e}"

        with ThreadPoolExecutor(max_workers=2) as ex:  # 2 em paralelo para caber no limite gratuito
            for i, (qid, txt) in enumerate(ex.map(answer, rows), 1):
                res[qid] = {"text": txt}
                prog.progress(i / len(rows), text=f"Respondendo… {i}/{len(rows)}")
        prog.progress(1.0, text="Julgando as respostas contra o gabarito…")
        items = [{"id": r["ID"], "pergunta": r["Pergunta do cliente"], "gabarito": r["Resposta correta"], "resposta": res[r["ID"]]["text"]} for r in rows]
        judge_prompt = ("Você é um avaliador. Para cada item, diga se a RESPOSTA do bot está correta em relação ao GABARITO "
                        "(mesmos números, condições essenciais e mesma conclusão; redação diferente é ok). Quando o gabarito diz que "
                        "não consta na base, a resposta só é correta se recusar sem inventar valores.\n"
                        'Devolva apenas um JSON no formato {"itens":[{"id":"Q01","ok":true,"why":"motivo curto se errado, senão vazio"}]}.\n\n'
                        f"ITENS:\n{json.dumps(items, ensure_ascii=False)}")
        try:
            out = llm([{"role": "user", "content": judge_prompt}], temperature=0).choices[0].message.content
            for x in json.loads(re.search(r"\{.*\}", out, re.S).group(0)).get("itens", []):
                if x.get("id") in res:
                    res[x["id"]].update(ok=bool(x.get("ok")), why=x.get("why", ""))
        except Exception as e:
            st.warning(f"Não consegui julgar as respostas automaticamente: {e}")
        prog.empty()
        st.session_state.eval = res

    res = st.session_state.get("eval", {})
    ids = lambda t: set(re.findall(r"R\d{3}", t or ""))
    judged = [r for r in rows if "ok" in res.get(r["ID"], {})]
    ib = [r for r in judged if r["ID da regra"] != "—"]
    out_ = [r for r in judged if r["ID da regra"] == "—"]
    amb = [r for r in judged if r["Dificuldade"] == "Ambígua"]
    pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "–"
    k = st.columns(5)
    k[0].metric("Busca: regra certa no top 5", pct(sum(recall.values()), len(recall)), help="Só a busca, sem LLM")
    k[1].metric("Acerto", pct(sum(res[r["ID"]]["ok"] for r in judged), len(judged)))
    k[2].metric("Citação do ID certo", pct(sum(r["ID da regra"] in ids(res[r["ID"]]["text"]) for r in ib), len(ib)))
    k[3].metric("Vigência", pct(sum(res[r["ID"]]["ok"] and old_id.get(r["ID"]) not in ids(res[r["ID"]]["text"]) for r in amb), len(amb)))
    k[4].metric("Recusa fora da base", pct(sum(res[r["ID"]]["ok"] and not ids(res[r["ID"]]["text"]) for r in out_), len(out_)))

    table = [{
        "ID": r["ID"], "Pergunta": r["Pergunta do cliente"], "Tipo": r["Dificuldade"],
        "Esperado": f'{r["Resposta correta"]} [{r["ID da regra"]}]',
        "Resposta do bot": res.get(r["ID"], {}).get("text", ""),
        "Recuperou": "n/a" if r["ID da regra"] == "—" else ("sim" if recall[r["ID"]] else "não"),
        "Correta": {True: "✓", False: "✗"}.get(res.get(r["ID"], {}).get("ok"), ""),
        "Motivo": res.get(r["ID"], {}).get("why", ""),
    } for r in rows]
    st.dataframe(table, hide_index=True, use_container_width=True, height=560)
    st.caption("“Recuperou” mede só a busca. “Correta” é julgada pelo próprio modelo comparando com o gabarito; citação, vigência e recusa são checadas por regra.")

# ---------------------------------------------------------------- base
with tab_base:
    st.subheader(f"{len(kb)} regras · as substituídas ficam fora da busca")
    st.dataframe(kb, hide_index=True, use_container_width=True, height=620)

st.caption(f"Modelo: {MODEL} · Busca: BM25 sobre as regras vigentes (top 5)")
