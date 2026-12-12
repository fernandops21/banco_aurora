"""Roda a avaliação contra o gabarito UMA vez e salva em avaliacao_resultado.json.

Uso (no seu computador, com a chave do modelo):
    set LLM_API_KEY=sua_chave        (Windows PowerShell: $env:LLM_API_KEY="sua_chave")
    python gerar_avaliacao.py

Depois, é só commitar o avaliacao_resultado.json: o painel (/painel) mostra esse resultado sem rodar de novo.
"""
import os
import time
from pathlib import Path

from avaliacao import avaliar, salvar
from llm import chave_api, criar_chat
from rag import BM25, load_base

ROOT = Path(__file__).parent
SAIDA = ROOT / "avaliacao_resultado.json"


def main():
    chave = chave_api()
    if not chave:
        raise SystemExit("Defina LLM_API_KEY antes de rodar.")
    kb, gab = load_base(str(ROOT / "base_banco_aurora.xlsx"))
    t0 = time.time()
    res = avaliar(gab.to_dict("records"), BM25(kb), criar_chat(chave),
                  top_k=int(os.getenv("RAG_TOP_K", "4")), limiar=float(os.getenv("RAG_LIMIAR", "1.0")),
                  n_trocas=int(os.getenv("HISTORICO_TROCAS", "5")),
                  progresso=lambda f, n: print(f"  {f}/{n}", flush=True))
    salvar(res, SAIDA)
    print(f"Pronto em {round(time.time() - t0)} s. Resultado salvo em {SAIDA}")


if __name__ == "__main__":
    main()
