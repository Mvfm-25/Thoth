# PROTÓTIPO. Lê o JSON do Thoth e monta o 'arquivo.db', já com as mensagens agrupadas em conversas.
# O banco é descartável: pode apagar e rodar de novo. O JSON nunca é alterado.
#
#   python importar.py [--json ../servidor_<id>.json] [--silencio 60]

import argparse
import json
import mimetypes
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
from bots import ehBot, ehComando  # A mesma regra do Tycho e do Wrapped, para as contas baterem.

BANCO = os.path.join(AQUI, "arquivo.db")
FUSO = ZoneInfo("America/Sao_Paulo")

ESQUEMA = """
CREATE TABLE canal (id INTEGER PRIMARY KEY, nome TEXT);
CREATE TABLE autor (id INTEGER PRIMARY KEY, nome TEXT, bot INTEGER);
CREATE TABLE conversa (
    id INTEGER PRIMARY KEY, canal_id INTEGER, inicio TEXT, fim TEXT,
    mensagens INTEGER, pessoas INTEGER, midias INTEGER, abertura TEXT
);
CREATE TABLE mensagem (
    id INTEGER PRIMARY KEY, canal_id INTEGER, autor_id INTEGER, conversa_id INTEGER,
    data TEXT, texto TEXT, bot INTEGER
);
CREATE TABLE anexo (
    id INTEGER PRIMARY KEY, mensagem_id INTEGER, sha256 TEXT, caminho TEXT, nome TEXT,
    tipo TEXT, tamanho INTEGER, largura INTEGER, altura INTEGER
);
CREATE VIRTUAL TABLE busca USING fts5(texto, content='', tokenize="unicode61 remove_diacritics 2");
"""

INDICES = """
CREATE INDEX i_msg_conversa ON mensagem(conversa_id, id);
CREATE INDEX i_msg_autor ON mensagem(autor_id, conversa_id);
CREATE INDEX i_anexo_msg ON anexo(mensagem_id);
CREATE INDEX i_anexo_sha ON anexo(sha256);
CREATE INDEX i_conv_canal ON conversa(canal_id, inicio);
"""


def separaConversas(mensagens, silencio):
    """Agrupa as mensagens (em ordem) de um canal. Uma conversa acaba quando nenhuma PESSOA fala
    por mais que 'silencio'. Bots não abrem nem prolongam conversa: entram na que estiver em andamento."""
    grupos, ultima = [], None
    for m in mensagens:
        emAndamento = ultima is not None and m["quando"] - ultima <= silencio
        if m["bot"]:
            if emAndamento:
                grupos[-1].append(m)
            continue
        if not emAndamento:
            grupos.append([])
        grupos[-1].append(m)
        ultima = m["quando"]
    return grupos


def fraseDeAbertura(pessoas):
    """Primeira mensagem com texto de verdade; é o que dá 'título' à conversa."""
    for m in pessoas:
        texto = m["conteudo"].strip()
        if texto and not texto.startswith(("http://", "https://")) and not ehComando(texto):
            return texto[:300]
    return ""


def tipoDoArquivo(arquivo):
    """O Discord nem sempre informa o tipo; nesse caso, deduz pela extensão."""
    tipo = arquivo.get("tipo") or mimetypes.guess_type(arquivo["nome_original"])[0]
    return (tipo or "application/octet-stream").split(";")[0]


def local(m):
    return m["quando"].astimezone(FUSO).strftime("%Y-%m-%d %H:%M:%S")


def main():
    ap = argparse.ArgumentParser(description="Monta o banco do protótipo.")
    ap.add_argument("--json", default=os.path.join(RAIZ, "servidor_410599528178384907.json"))
    ap.add_argument("--silencio", type=int, default=60, help="minutos de silêncio que encerram a conversa")
    args = ap.parse_args()

    with open(args.json, encoding="utf-8") as f:
        servidor = json.load(f)

    if os.path.exists(BANCO):
        os.remove(BANCO)
    con = sqlite3.connect(BANCO)
    con.executescript(ESQUEMA)
    silencio = timedelta(minutes=args.silencio)

    for canal in servidor["canais"]:
        con.execute("INSERT INTO canal VALUES (?,?)", (canal["id"], canal["nome"]))
        mensagens = sorted(canal["mensagens"], key=lambda m: m["id"])
        for m in mensagens:
            m["quando"] = datetime.fromisoformat(m["data"])
            m["bot"] = ehBot(m)

        conversaDe = {}
        for grupo in separaConversas(mensagens, silencio):
            pessoas = [m for m in grupo if not m["bot"]]
            cur = con.execute(
                "INSERT INTO conversa (canal_id,inicio,fim,mensagens,pessoas,midias,abertura) VALUES (?,?,?,?,?,?,?)",
                (canal["id"], local(pessoas[0]), local(pessoas[-1]), len(pessoas),
                 len({m["autor_id"] for m in pessoas}), sum(len(m["arquivos"]) for m in pessoas),
                 fraseDeAbertura(pessoas)))
            for m in grupo:
                conversaDe[m["id"]] = cur.lastrowid

        for m in mensagens:
            con.execute("INSERT OR REPLACE INTO autor VALUES (?,?,?)", (m["autor_id"], m["autor_nome"], m["bot"]))
            con.execute("INSERT INTO mensagem VALUES (?,?,?,?,?,?,?)",
                        (m["id"], canal["id"], m["autor_id"], conversaDe.get(m["id"]), local(m),
                         m["conteudo"], m["bot"]))
            if m["conteudo"] and not m["bot"]:
                con.execute("INSERT INTO busca (rowid, texto) VALUES (?,?)", (m["id"], m["conteudo"]))
            for a in m["arquivos"]:
                if isinstance(a, str):  # Formato antigo do JSON: só a URL, que já expirou.
                    continue
                con.execute("INSERT INTO anexo VALUES (?,?,?,?,?,?,?,?,?)",
                            (a["attachment_id"], m["id"], a["sha256"], a["caminho_local"], a["nome_original"],
                             tipoDoArquivo(a), a["tamanho"], a["largura"], a["altura"]))

    con.executescript(INDICES)
    con.commit()
    for rotulo, sql in (("mensagens", "SELECT count(*) FROM mensagem WHERE NOT bot"),
                        ("blocos", "SELECT count(*) FROM conversa"),
                        ("conversas (2+ pessoas)", "SELECT count(*) FROM conversa WHERE pessoas > 1"),
                        ("anexos", "SELECT count(*) FROM anexo")):
        print(f"{rotulo}: {con.execute(sql).fetchone()[0]}")


if __name__ == "__main__":
    main()
