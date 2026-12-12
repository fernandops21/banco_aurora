"""Persistência em SQLite: conversas, mensagens (mascaradas), feedback e transbordos."""
import json
import os
import random
import sqlite3
import time
from pathlib import Path

CAMINHO = Path(os.getenv("SQLITE_PATH", Path(__file__).parent / "aurora.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio REAL NOT NULL,
    fim REAL,
    status TEXT,              -- resolvida_bot | transbordo
    csat INTEGER
);
CREATE TABLE IF NOT EXISTS mensagens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversa_id INTEGER NOT NULL,
    papel TEXT NOT NULL,      -- cliente | assistente
    texto_mascarado TEXT NOT NULL,
    fontes TEXT,
    acao TEXT,
    motivo TEXT,
    timestamp REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    mensagem_id INTEGER NOT NULL,
    valor INTEGER NOT NULL,   -- +1 | -1
    timestamp REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS transbordos (
    conversa_id INTEGER PRIMARY KEY,
    motivo TEXT,
    origem TEXT,              -- cliente | bot
    resumo TEXT,
    criado_em REAL NOT NULL,
    assumido_em REAL,
    concluido_em REAL
);
"""


def _con():
    con = sqlite3.connect(CAMINHO, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def iniciar_conversa() -> int:
    with _con() as c:
        return c.execute("INSERT INTO conversas (inicio) VALUES (?)", (time.time(),)).lastrowid


def registrar_mensagem(conversa_id, papel, texto, fontes=None, acao=None, motivo=None) -> int:
    with _con() as c:
        return c.execute(
            "INSERT INTO mensagens (conversa_id, papel, texto_mascarado, fontes, acao, motivo, timestamp) "
            "VALUES (?,?,?,?,?,?,?)",
            (conversa_id, papel, texto, json.dumps(fontes or [], ensure_ascii=False), acao, motivo, time.time()),
        ).lastrowid


def registrar_feedback(mensagem_id: int, valor: int) -> None:
    with _con() as c:
        c.execute("INSERT INTO feedback (mensagem_id, valor, timestamp) VALUES (?,?,?)",
                  (mensagem_id, 1 if valor > 0 else -1, time.time()))


def registrar_transbordo(conversa_id, motivo, origem, resumo) -> None:
    with _con() as c:
        c.execute("INSERT OR REPLACE INTO transbordos (conversa_id, motivo, origem, resumo, criado_em) "
                  "VALUES (?,?,?,?,?)", (conversa_id, motivo, origem, resumo, time.time()))
        c.execute("UPDATE conversas SET status='transbordo' WHERE id=?", (conversa_id,))


def encerrar_conversa(conversa_id, csat: int | None) -> None:
    """Fim do atendimento pelo cliente. Em transbordo, o fim vale até o atendente concluir (concluir_transbordo
    sobrescreve com a hora real da conclusão). Sem transbordo, a conversa vira 'resolvida_bot'."""
    with _con() as c:
        c.execute("UPDATE conversas SET csat=? WHERE id=?", (csat, conversa_id))
        c.execute("UPDATE conversas SET fim=COALESCE(fim, ?), status=COALESCE(status, 'resolvida_bot') WHERE id=?",
                  (time.time(), conversa_id))


def assumir(conversa_id) -> None:
    with _con() as c:
        c.execute("UPDATE transbordos SET assumido_em=? WHERE conversa_id=?", (time.time(), conversa_id))


def concluir_transbordo(conversa_id) -> None:
    agora = time.time()
    with _con() as c:
        c.execute("UPDATE transbordos SET concluido_em=? WHERE conversa_id=?", (agora, conversa_id))
        c.execute("UPDATE conversas SET fim=? WHERE id=?", (agora, conversa_id))


def fila() -> list[dict]:
    with _con() as c:
        rows = c.execute(
            "SELECT t.*, cv.csat FROM transbordos t JOIN conversas cv ON cv.id = t.conversa_id "
            "WHERE t.concluido_em IS NULL ORDER BY t.criado_em").fetchall()
        return [dict(r) for r in rows]


def historico_mascarado(conversa_id) -> list[dict]:
    with _con() as c:
        rows = c.execute("SELECT papel, texto_mascarado, acao, motivo FROM mensagens "
                         "WHERE conversa_id=? ORDER BY id", (conversa_id,)).fetchall()
        return [dict(r) for r in rows]


def kpis() -> dict:
    with _con() as c:
        q = lambda sql, *p: c.execute(sql, p).fetchone()[0]
        total = q("SELECT COUNT(*) FROM conversas WHERE status IS NOT NULL")
        transb = q("SELECT COUNT(*) FROM conversas WHERE status='transbordo'")
        motivos = [dict(r) for r in c.execute(
            "SELECT motivo, origem, COUNT(*) AS n FROM transbordos GROUP BY motivo, origem").fetchall()]
        tma_bot = c.execute("SELECT AVG(fim-inicio), COUNT(*) FROM conversas "
                            "WHERE status='resolvida_bot' AND fim IS NOT NULL").fetchone()
        tma_tr = c.execute("SELECT AVG(fim-inicio), COUNT(*) FROM conversas "
                           "WHERE status='transbordo' AND fim IS NOT NULL").fetchone()
        csat = c.execute("SELECT AVG(csat), COUNT(csat) FROM conversas WHERE csat IS NOT NULL").fetchone()
        respostas = q("SELECT COUNT(*) FROM mensagens WHERE papel='assistente'")
        avaliadas = q("SELECT COUNT(*) FROM feedback")
        positivas = q("SELECT COUNT(*) FROM feedback WHERE valor=1")
    return {
        "total": total, "transbordos": transb, "motivos": motivos,
        "tma_bot": tma_bot[0], "n_bot": tma_bot[1], "tma_transbordo": tma_tr[0], "n_transbordo": tma_tr[1],
        "csat": csat[0], "n_csat": csat[1],
        "respostas": respostas, "avaliadas": avaliadas, "positivas": positivas,
    }


def zerar() -> None:
    with _con() as c:
        for t in ("conversas", "mensagens", "feedback", "transbordos"):
            c.execute(f"DELETE FROM {t}")


def gerar_demo(n: int = 60, seed: int | None = None) -> None:
    """Dados FICTÍCIOS para demonstrar o painel. Apagáveis com zerar()."""
    rnd = random.Random(seed)
    agora = time.time()
    motivos = ["pedido_cliente", "dados_da_conta", "frustracao", "sem_resposta_na_base"]
    with _con() as c:
        for _ in range(n):
            inicio = agora - rnd.uniform(0, 30 * 86400)
            transbordo = rnd.random() < 0.25
            csat = rnd.choice([1, 2, 3, 4, 4, 5, 5, 5])
            cur = c.execute("INSERT INTO conversas (inicio, fim, status, csat) VALUES (?,?,?,?)",
                            (inicio, None, "transbordo" if transbordo else "resolvida_bot", csat))
            cid = cur.lastrowid
            fim = inicio + rnd.uniform(60, 240) if not transbordo else inicio + rnd.uniform(400, 1200)
            if transbordo:
                motivo = rnd.choice(motivos)
                origem = "cliente" if motivo == "pedido_cliente" else "bot"
                criado = inicio + 60
                assumido = criado + rnd.uniform(30, 300) if rnd.random() < 0.8 else None
                concluido = fim if rnd.random() < 0.7 else None
                c.execute("INSERT INTO transbordos (conversa_id, motivo, origem, resumo, criado_em, assumido_em, concluido_em) "
                          "VALUES (?,?,?,?,?,?,?)",
                          (cid, motivo, origem, "Resumo fictício da dúvida do cliente.", criado, assumido, concluido))
            else:
                c.execute("UPDATE conversas SET fim=? WHERE id=?", (fim, cid))
            c.execute("INSERT INTO mensagens (conversa_id, papel, texto_mascarado, fontes, acao, motivo, timestamp) "
                      "VALUES (?,?,?,?,?,?,?)", (cid, "cliente", "Dúvida fictícia sobre tarifa.", "[]", None, None, inicio))
            mid = c.execute("INSERT INTO mensagens (conversa_id, papel, texto_mascarado, fontes, acao, motivo, timestamp) "
                            "VALUES (?,?,?,?,?,?,?)",
                            (cid, "assistente", "Resposta fictícia.", "[]", "transbordar" if transbordo else "responder",
                             None, inicio + 10)).lastrowid
            if rnd.random() < 0.4:
                c.execute("INSERT INTO feedback (mensagem_id, valor, timestamp) VALUES (?,?,?)",
                          (mid, 1 if rnd.random() < 0.7 else -1, inicio + 20))
