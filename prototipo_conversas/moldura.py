# PROTÓTIPO DESCARTÁVEL. Layout «em moldura»: três painéis de tela inteira, cada um com
# a própria rolagem, no espírito das páginas com <frameset> dos anos 90. Usa o mesmo
# arquivo.db e as mesmas rotas de mídia do web.py, que não é alterado.
#
#   python moldura.py  ->  http://127.0.0.1:5078/m/

from datetime import datetime

from flask import abort, render_template, request, url_for

import web
from web import app, consulta, duracao, participantes, quando, tempoDa, termoFts

POR_LISTA = 150


# ---------------------------------------------------------------- filtros

def lerFiltros():
    f = {"busca": request.args.get("busca", "").strip(),
         "canal": request.args.get("canal", type=int),
         "ano": request.args.get("ano", type=int),
         "pessoa": request.args.get("pessoa", type=int),
         "midia": request.args.get("midia") == "1",
         "ordem": request.args.get("ordem") if request.args.get("ordem") in web.ORDENS else "recentes",
         "pagina": request.args.get("pagina", type=int),
         "c": request.args.get("c", type=int)}

    def endereco(rota="moldura", **troca):
        """Endereço com os filtros atuais, trocando só o que se pede. Mudar um filtro volta à página 1."""
        if set(troca) - {"c", "pagina"}:
            troca.setdefault("pagina", None)
        valores = {k: (1 if v is True else v or None) for k, v in {**f, **troca}.items()}
        if valores["ordem"] == "recentes":
            valores["ordem"] = None
        return url_for(rota, **valores)

    return f, endereco


def listaConversas(f):
    onde, args = ["1"], []
    termo = termoFts(f["busca"])
    if termo:
        onde.append("""c.id IN (SELECT m.conversa_id FROM busca JOIN mensagem m ON m.id = busca.rowid
                                WHERE busca MATCH ?)""")
        args.append(termo)
    else:
        onde.append("c.pessoas > 1")
    if f["canal"]:
        onde.append("c.canal_id = ?")
        args.append(f["canal"])
    if f["ano"]:
        onde.append("substr(c.inicio, 1, 4) = ?")
        args.append(str(f["ano"]))
    if f["pessoa"]:
        onde.append("c.id IN (SELECT conversa_id FROM mensagem WHERE autor_id = ?)")
        args.append(f["pessoa"])
    if f["midia"]:
        onde.append("c.midias > 0")
    onde = " AND ".join(onde)

    total = consulta(f"SELECT count(*) FROM conversa c WHERE {onde}", args)[0][0]
    paginas = max(1, -(-total // POR_LISTA))
    pagina = min(max(1, f["pagina"] or 1), paginas)
    linhas = consulta(f"""SELECT c.*, k.nome AS canal FROM conversa c JOIN canal k ON k.id = c.canal_id
                          WHERE {onde} ORDER BY {web.ORDENS[f["ordem"]][1]}, c.id LIMIT ? OFFSET ?""",
                      (*args, POR_LISTA, (pagina - 1) * POR_LISTA))
    return total, linhas, pagina, paginas


# ------------------------------------------------------- painel da direita

def dadosConversa(conversaId):
    """O mesmo agrupamento em falas do web.py: mesma pessoa, menos de 5 min entre mensagens."""
    achada = consulta("""SELECT c.*, k.nome AS canal FROM conversa c JOIN canal k ON k.id = c.canal_id
                         WHERE c.id = ?""", (conversaId,))
    if not achada:
        abort(404)
    c = achada[0]
    anexos = {}
    for a in consulta("""SELECT a.* FROM anexo a JOIN mensagem m ON m.id = a.mensagem_id
                         WHERE m.conversa_id = ? ORDER BY a.id""", (conversaId,)):
        anexos.setdefault(a["mensagem_id"], []).append(a)

    falas, anterior = [], None
    for m in consulta("""SELECT m.*, a.nome FROM mensagem m JOIN autor a ON a.id = m.autor_id
                         WHERE m.conversa_id = ? ORDER BY m.id""", (conversaId,)):
        pausa = (quando(m["data"]) - quando(anterior["data"])).total_seconds() if anterior else 0
        virouDia = anterior is None or anterior["data"][:10] != m["data"][:10]
        if virouDia or pausa >= 300 or anterior["autor_id"] != m["autor_id"]:
            falas.append({"nome": m["nome"], "bot": m["bot"], "data": m["data"], "mensagens": [],
                          "dia": m["data"] if virouDia else None,
                          "pausa": duracao(pausa) if pausa >= 900 else None})
        falas[-1]["mensagens"].append(dict(m, anexos=anexos.get(m["id"], [])))
        anterior = m

    def vizinha(sinal, ordem, extra=""):
        achadas = consulta(f"""SELECT * FROM conversa WHERE canal_id = ? AND (inicio, id) {sinal} (?, ?) {extra}
                               ORDER BY inicio {ordem}, id {ordem} LIMIT 1""", (c["canal_id"], c["inicio"], c["id"]))
        return achadas[0] if achadas else None

    return dict(c=c, falas=falas, gente=participantes(conversaId), duracao=tempoDa(c),
                anterior=vizinha("<", "DESC", "AND pessoas > 1"), proxima=vizinha(">", "ASC", "AND pessoas > 1"),
                blocoAntes=vizinha("<", "DESC"), blocoDepois=vizinha(">", "ASC"))


def dadosCapa():
    """A «home page»: neste dia, uma imagem sorteada, os números e as maiores conversas."""
    hoje = datetime.now()
    nesteDia = consulta("""SELECT c.*, k.nome AS canal FROM conversa c JOIN canal k ON k.id = c.canal_id
                           WHERE substr(c.inicio, 6, 5) = ? AND c.pessoas > 1 ORDER BY c.inicio""",
                        (f"{hoje:%m-%d}",))
    sorteio = consulta("""SELECT a.sha256, a.nome, m.conversa_id, m.data, au.nome AS autor
                          FROM anexo a JOIN mensagem m ON m.id = a.mensagem_id JOIN autor au ON au.id = m.autor_id
                          WHERE a.sha256 IS NOT NULL AND a.tipo LIKE 'image/%' AND a.tipo <> 'image/svg+xml'
                          AND NOT m.bot ORDER BY random() LIMIT 1""")
    numeros = consulta("""SELECT (SELECT count(*) FROM mensagem WHERE NOT bot) AS mensagens,
                                 (SELECT count(*) FROM conversa WHERE pessoas > 1) AS conversas,
                                 (SELECT count(DISTINCT sha256) FROM anexo WHERE sha256 IS NOT NULL) AS arquivos,
                                 (SELECT min(data) FROM mensagem) AS primeira,
                                 (SELECT max(data) FROM mensagem) AS ultima""")[0]
    maiores = consulta("""SELECT c.*, k.nome AS canal FROM conversa c JOIN canal k ON k.id = c.canal_id
                          ORDER BY c.mensagens DESC LIMIT 6""")
    return dict(hoje=hoje, nesteDia=nesteDia, sorteio=sorteio[0] if sorteio else None,
                numeros=numeros, maiores=maiores)


def painelDireito(f):
    if f["c"]:
        return "moldura/_conversa.html", dadosConversa(f["c"])
    return "moldura/_capa.html", dadosCapa()


# ------------------------------------------------------------------ rotas

@app.route("/m/")
def moldura():
    f, endereco = lerFiltros()
    total, linhas, pagina, paginas = listaConversas(f)
    modelo, dados = painelDireito(f)
    return render_template(
        "moldura/pagina.html", f=f, endereco=endereco, total=total, linhas=linhas, pagina=pagina,
        paginas=paginas, painel=modelo, ordens=web.ORDENS, **dados,
        canais=consulta("""SELECT k.id, k.nome, count(*) AS n FROM conversa c JOIN canal k ON k.id = c.canal_id
                           WHERE c.pessoas > 1 GROUP BY k.id ORDER BY n DESC"""),
        anos=consulta("""SELECT substr(inicio, 1, 4) AS ano, count(*) AS n FROM conversa WHERE pessoas > 1
                         GROUP BY ano ORDER BY ano"""),
        pessoas=consulta("""SELECT a.id, a.nome, count(*) AS n FROM mensagem m JOIN autor a ON a.id = m.autor_id
                            WHERE NOT m.bot GROUP BY a.id HAVING n >= 100 ORDER BY n DESC"""))


@app.route("/m/painel")
def painel():
    """Só o painel da direita, para o JavaScript trocar a conversa sem recarregar a lista."""
    f, endereco = lerFiltros()
    modelo, dados = painelDireito(f)
    return render_template(modelo, f=f, endereco=endereco, **dados)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5078, threaded=True)
