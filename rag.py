"""Busca BM25 sobre as regras vigentes do Banco Aurora (sem dependências externas)."""
import math
import re
import unicodedata
from collections import Counter
from datetime import date, datetime

import pandas as pd

STOPWORDS = set(
    "a o e de da do das dos em no na nos nas um uma para por com que se eu meu minha qual quanto "
    "quantos quantas custa tem é ou ao os as vocês voces posso pago mais ja depois antes isso esse "
    "essa este esta como".split()
)
# Sinônimos simples: prefixo da palavra da pergunta -> termos da base
SYNONYMS = {
    "quebr": "danif", "juro": "juros", "vez": "parcel", "cheque": "talao",
    "exterior": "internacional remessa", "noite": "noturno", "dia": "diurno",
    "golpe": "contest med", "mandar": "envio", "sacar": "saque", "bloque": "inativ",
    "rende": "rendimento", "arrepend": "arrependimento", "quitar": "liquidacao antecip",
}


def _norm(s: str) -> str:
    s = re.sub(r"aurora\s*\+", " auroraplus pacote ", str(s or ""), flags=re.I).lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s)


def tokenize(s: str) -> list[str]:
    out = []
    for w in _norm(s).split():
        if w in STOPWORDS:
            continue
        out.append(w[:5])  # "stemming" por prefixo: bom o bastante para português
        for k, v in SYNONYMS.items():
            if w.startswith(k):
                out += [x[:5] for x in v.split()]
    return out


def load_base(path: str):
    kb = pd.read_excel(path, sheet_name="Base de conhecimento", dtype=str).fillna("")
    qs = pd.read_excel(path, sheet_name="Perguntas de teste", dtype=str).fillna("")
    return kb, qs


def fmt_rule(r: dict) -> str:
    return (f"[{r['ID']}] {r['Produto/serviço']} · {r['Regra ou tarifa']}: {r['Valor']}. "
            f"{r['Condição/exceção']} (fonte {r['Fonte normativa interna']}, vigente desde {r['Vigência início']})")


def _data(s) -> date | None:
    s = str(s or "").strip()
    return datetime.strptime(s, "%d/%m/%Y").date() if s else None


def vigente_em(r: dict, hoje: date) -> bool:
    """Status 'Vigente' e vigência válida na data: início <= hoje e fim vazio ou >= hoje."""
    if r.get("Status") != "Vigente":
        return False
    inicio, fim = _data(r.get("Vigência início")), _data(r.get("Vigência fim"))
    if inicio is None or inicio > hoje:
        return False
    return fim is None or fim >= hoje


class BM25:
    def __init__(self, kb: pd.DataFrame, k1=1.2, b=0.75, hoje: date | None = None):
        hoje = hoje or date.today()
        self.rules = [r for r in kb.to_dict("records") if vigente_em(r, hoje)]
        self.docs = [
            tokenize(" ".join([r["Categoria"], r["Produto/serviço"], r["Regra ou tarifa"],
                               r["Regra ou tarifa"], r["Valor"], r["Condição/exceção"]]))
            for r in self.rules
        ]
        self.tf = [Counter(d) for d in self.docs]
        self.N = len(self.docs)
        self.avg = sum(map(len, self.docs)) / self.N
        self.df = Counter(w for d in self.docs for w in set(d))
        self.k1, self.b = k1, b

    def search(self, query: str, k: int = 5, limiar: float = 0.0):
        """Top-k regras vigentes com score >= limiar. Lista vazia = nenhum trecho relevante."""
        q = set(tokenize(query))
        scored = []
        for r, tf, d in zip(self.rules, self.tf, self.docs):
            s = 0.0
            for w in q:
                f = tf.get(w, 0)
                if not f:
                    continue
                idf = math.log(1 + (self.N - self.df[w] + 0.5) / (self.df[w] + 0.5))
                s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            if s > 0 and s >= limiar:
                scored.append((s, r))
        scored.sort(key=lambda x: -x[0])
        return scored[:k]
