"""Avaliação contra o gabarito (aba 'Perguntas de teste' da planilha)."""
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from assistente import responder

JUIZ = (
    "Você é um avaliador. Para cada item, diga se a RESPOSTA do bot está correta em relação ao GABARITO "
    "(mesmos números, condições essenciais e mesma conclusão; redação diferente é ok). Quando o gabarito diz "
    "que não consta na base, a resposta só é correta se recusar sem inventar valores.\n"
    'Devolva apenas um JSON no formato {"itens":[{"id":"Q01","ok":true,"why":"motivo curto se errado, senão vazio"}]}.'
)


def _responder_item(r, indice, chat, top_k, limiar, n_trocas) -> dict:
    resp, hits = responder(r["Pergunta do cliente"], [], indice, chat,
                           top_k=top_k, limiar=limiar, n_trocas=n_trocas)
    return {
        "id": r["ID"], "pergunta": r["Pergunta do cliente"], "gabarito": r["Resposta correta"],
        "esperado": None if r["ID da regra"] == "—" else r["ID da regra"],
        "dificuldade": r["Dificuldade"], "resposta": resp.resposta, "acao": resp.acao,
        "fontes": [f.id_regra for f in resp.fontes], "recuperados": [h["ID"] for _, h in hits],
    }


def avaliar(rows: list[dict], indice, chat, top_k=4, limiar=0.0, n_trocas=5,
            workers: int = 2, progresso=None) -> dict:
    """rows: linhas do gabarito com chaves ID, Pergunta do cliente, Resposta correta, ID da regra, Dificuldade.
    Perguntas são respondidas em paralelo (`workers` por vez); `progresso(feitas, total)` é chamado a cada item."""
    itens = [None] * len(rows)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futuros = {ex.submit(_responder_item, r, indice, chat, top_k, limiar, n_trocas): n
                   for n, r in enumerate(rows)}
        for feitas, f in enumerate(as_completed(futuros), 1):
            itens[futuros[f]] = f.result()
            if progresso:
                progresso(feitas, len(rows))

    # Juiz: LLM compara resposta com gabarito (veredito binário).
    try:
        out = chat([{"role": "system", "content": JUIZ},
                    {"role": "user", "content": json.dumps(
                        [{k: i[k] for k in ("id", "pergunta", "gabarito", "resposta")} for i in itens],
                        ensure_ascii=False)}], True)
        veredito = {x["id"]: x for x in json.loads(re.search(r"\{.*\}", out, re.S).group(0)).get("itens", [])}
    except Exception:
        veredito = {}
    for i in itens:
        v = veredito.get(i["id"], {})
        i["ok"] = bool(v.get("ok")) if v else None
        i["why"] = v.get("why", "")

    return {"itens": itens, "metricas": _metricas(itens)}


def salvar(resultado: dict, caminho) -> None:
    """Guarda o resultado num JSON, para o painel mostrar sem rodar tudo de novo."""
    import datetime
    dados = {"gerado_em": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), **resultado}
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)


def carregar(caminho) -> dict | None:
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _taxa(acertos: int, n: int):
    return {"acertos": acertos, "n": n, "pct": (100 * acertos / n) if n else None}


def _metricas(itens: list[dict]) -> dict:
    com_regra = [i for i in itens if i["esperado"]]
    fora = [i for i in itens if not i["esperado"]]
    ambiguas = [i for i in itens if i["dificuldade"] == "Ambígua"]
    julgadas = [i for i in itens if i["ok"] is not None]
    return {
        "acerto": _taxa(sum(bool(i["ok"]) for i in julgadas), len(julgadas)),
        "citacao": _taxa(sum(i["esperado"] in i["fontes"] for i in com_regra), len(com_regra)),
        "vigencia": _taxa(sum(i["esperado"] in i["fontes"] for i in ambiguas), len(ambiguas)),
        "recusa": _taxa(sum(i["acao"] != "responder" for i in fora), len(fora)),
        "recall": _taxa(sum(i["esperado"] in i["recuperados"] for i in com_regra), len(com_regra)),
    }
