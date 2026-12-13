# PROTÓTIPO. Catálogo de conversas do G.D.M., só para esta máquina.
#
#   python web.py   ->  http://127.0.0.1:5077

import os
import re
import sqlite3
import subprocess
from datetime import datetime

from flask import Flask, abort, g, render_template, request, send_file, url_for
from markupsafe import Markup, escape
from PIL import Image, ImageOps

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
BANCO = os.path.join(AQUI, "arquivo.db")
MINIATURAS = os.path.join(AQUI, "miniaturas")
POR_PAGINA = 30
ORDENS = {"recentes": ("mais recentes", "c.inicio DESC"),
          "antigas": ("mais antigas", "c.inicio"),
          "longas": ("mais longas", "c.mensagens DESC")}

app = Flask(__name__)


def consulta(sql, args=()):
    if "con" not in g:
        g.con = sqlite3.connect(f"file:{BANCO}?mode=ro", uri=True)
        g.con.row_factory = sqlite3.Row
    return g.con.execute(sql, args).fetchall()


@app.teardown_appcontext
def fechaBanco(_erro):
    if "con" in g:
        g.con.close()


# ---------------------------------------------------------------- formatação

def quando(texto):
    return datetime.strptime(texto, "%Y-%m-%d %H:%M:%S")


@app.template_filter("milhar")
def milhar(n):
    return f"{n:,}".replace(",", ".")


@app.template_filter("dia")
def dia(texto):
    return quando(texto).strftime("%d/%m/%Y")


@app.template_filter("diaLongo")
def diaLongo(texto):
    t = quando(texto)
    semana = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][t.weekday()]
    return f"{semana}, {t:%d/%m/%Y}"


@app.template_filter("hora")
def hora(texto):
    return quando(texto).strftime("%Hh%M")


@app.template_filter("tamanho")
def tamanho(n):
    return f"{n / 1e6:.1f} MB".replace(".", ",") if n >= 1e5 else f"{max(1, n // 1000)} kB"


def duracao(segundos):
    minutos = int(segundos // 60)
    if minutos < 1:
        return "menos de 1 min"
    if minutos < 60:
        return f"{minutos} min"
    return f"{minutos // 60}h{minutos % 60:02d}"


# Tudo que o Discord escreve com marcação própria. As alternativas são testadas na ordem.
REGEX_MARCACAO = re.compile(
    r"(?P<codigo>```.+?```|`[^`\n]+`)"
    r"|<@!?(?P<pessoa>\d+)>|<#(?P<canal>\d+)>|<a?:(?P<emoji>\w+):\d+>"
    r"|<?(?P<url>https?://[^\s<>]+)>?"
    r"|\*\*(?P<negrito>.+?)\*\*|~~(?P<riscado>.+?)~~", re.S)


@app.template_filter("discord")
def discord(texto):
    """Converte a marcação do Discord em HTML. Tudo que vem da mensagem passa por escape()."""
    if "nomes" not in g:
        g.nomes = {l["id"]: l["nome"] for l in consulta("SELECT id, nome FROM autor")}
        g.canais = {l["id"]: l["nome"] for l in consulta("SELECT id, nome FROM canal")}

    saida, fim = [], 0
    for m in REGEX_MARCACAO.finditer(texto):
        saida.append(escape(texto[fim:m.start()]))
        fim = m.end()
        if m["codigo"]:
            saida.append(Markup("<code>{}</code>").format(m["codigo"].strip("`")))
        elif m["pessoa"]:
            saida.append(Markup('<span class="mencao">@{}</span>').format(
                g.nomes.get(int(m["pessoa"]), "desconhecido")))
        elif m["canal"]:
            saida.append(Markup('<span class="mencao">#{}</span>').format(
                g.canais.get(int(m["canal"]), "canal-apagado")))
        elif m["emoji"]:
            saida.append(Markup('<span class="emoji">:{}:</span>').format(m["emoji"]))
        elif m["url"]:
            gif = re.match(r"https?://(?:www\.)?tenor\.com/view/(.+?)(?:-gif)?(?:-\d+)?$", m["url"])
            rotulo = "GIF · " + gif[1].replace("-", " ") if gif else m["url"]
            saida.append(Markup('<a href="{}" target="_blank" rel="noopener noreferrer"{}>{}</a>').format(
                m["url"], Markup(' class="gif"') if gif else "", rotulo))
        elif m["negrito"]:
            saida.append(Markup("<strong>{}</strong>").format(m["negrito"]))
        else:
            saida.append(Markup("<s>{}</s>").format(m["riscado"]))
    saida.append(escape(texto[fim:]))
    return Markup("").join(saida)


# ------------------------------------------------------------------- telas

def termoFts(busca):
    """Cada palavra vira um termo literal; a última aceita continuação ('gondo' acha 'gondola')."""
    palavras = re.findall(r"\w+", busca)
    return " ".join(f'"{p}"' for p in palavras) + "*" if palavras else None


def participantes(conversaId):
    return consulta("""SELECT a.id, a.nome, count(*) AS n FROM mensagem m JOIN autor a ON a.id = m.autor_id
                       WHERE m.conversa_id = ? AND NOT m.bot GROUP BY a.id ORDER BY n DESC""", (conversaId,))


def tempoDa(c):
    return duracao((quando(c["fim"]) - quando(c["inicio"])).total_seconds())


@app.route("/")
def catalogo():
    f = {"busca": request.args.get("busca", "").strip(),
         "canal": request.args.get("canal", type=int),
         "ano": request.args.get("ano", type=int),
         "pessoa": request.args.get("pessoa", type=int),
         "midia": request.args.get("midia") == "1",
         "soltas": request.args.get("soltas") == "1",
         "ordem": request.args.get("ordem") if request.args.get("ordem") in ORDENS else "recentes"}
    onde, args = ["1"], []
    termo = termoFts(f["busca"])
    if termo:
        # A busca olha tudo, inclusive as mensagens soltas: quem procura uma frase quer achá-la.
        onde.append("""c.id IN (SELECT m.conversa_id FROM busca JOIN mensagem m ON m.id = busca.rowid
                                WHERE busca MATCH ?)""")
        args.append(termo)
    elif not f["soltas"]:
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

    total, mensagens = consulta(f"SELECT count(*), coalesce(sum(mensagens), 0) FROM conversa c WHERE {onde}", args)[0]
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(max(1, request.args.get("pagina", 1, type=int)), paginas)
    linhas = consulta(f"""SELECT c.*, k.nome AS canal FROM conversa c JOIN canal k ON k.id = c.canal_id
                          WHERE {onde} ORDER BY {ORDENS[f["ordem"]][1]}, c.id LIMIT ? OFFSET ?""",
                      (*args, POR_PAGINA, (pagina - 1) * POR_PAGINA))
    conversas = []
    for l in linhas:
        tiras = consulta("""SELECT a.sha256, a.tipo FROM anexo a JOIN mensagem m ON m.id = a.mensagem_id
                            WHERE m.conversa_id = ? AND NOT m.bot AND a.sha256 IS NOT NULL
                            AND (a.tipo LIKE 'image/%' OR a.tipo LIKE 'video/%') ORDER BY m.id LIMIT 4""", (l["id"],))
        achados = consulta("""SELECT m.id, m.texto, a.nome FROM busca JOIN mensagem m ON m.id = busca.rowid
                              JOIN autor a ON a.id = m.autor_id
                              WHERE busca MATCH ? AND m.conversa_id = ? ORDER BY m.id LIMIT 3""",
                           (termo, l["id"])) if termo else []
        conversas.append(dict(l, gente=participantes(l["id"]), duracao=tempoDa(l), tiras=tiras, achados=achados))

    def endereco(**troca):
        valores = {k: (1 if v is True else v or None) for k, v in {**f, **troca}.items()}
        if valores["ordem"] == "recentes":
            valores["ordem"] = None
        return url_for("catalogo", **valores)

    return render_template(
        "catalogo.html", f=f, conversas=conversas, total=total, mensagens=mensagens,
        pagina=pagina, paginas=paginas, endereco=endereco, ordens=ORDENS,
        canais=consulta("""SELECT k.id, k.nome, count(*) AS n FROM conversa c JOIN canal k ON k.id = c.canal_id
                           WHERE c.pessoas > 1 GROUP BY k.id ORDER BY n DESC"""),
        anos=consulta("SELECT DISTINCT substr(inicio, 1, 4) AS ano FROM conversa ORDER BY ano DESC"),
        pessoas=consulta("""SELECT a.id, a.nome, count(*) AS n FROM mensagem m JOIN autor a ON a.id = m.autor_id
                            WHERE NOT m.bot GROUP BY a.id ORDER BY n DESC"""))


@app.route("/conversa/<int:conversaId>")
def conversa(conversaId):
    achada = consulta("""SELECT c.*, k.nome AS canal FROM conversa c JOIN canal k ON k.id = c.canal_id
                         WHERE c.id = ?""", (conversaId,))
    if not achada:
        abort(404)
    c = achada[0]
    anexos = {}
    for a in consulta("""SELECT a.* FROM anexo a JOIN mensagem m ON m.id = a.mensagem_id
                         WHERE m.conversa_id = ? ORDER BY a.id""", (conversaId,)):
        anexos.setdefault(a["mensagem_id"], []).append(a)

    # Falas: mensagens seguidas da mesma pessoa, com menos de 5 min entre elas, saem sob um nome só.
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

    return render_template(
        "conversa.html", c=c, falas=falas, gente=participantes(conversaId), duracao=tempoDa(c),
        anterior=vizinha("<", "DESC", "AND pessoas > 1"), proxima=vizinha(">", "ASC", "AND pessoas > 1"),
        blocoAntes=vizinha("<", "DESC"), blocoDepois=vizinha(">", "ASC"))


# ------------------------------------------------------------------- mídia

def anexoPorHash(sha):
    """Só serve o que está no banco e dentro de 'anexos/'."""
    achado = consulta("SELECT * FROM anexo WHERE sha256 = ? LIMIT 1", (sha,))
    if not achado:
        abort(404)
    pasta = os.path.realpath(os.path.join(RAIZ, "anexos"))
    caminho = os.path.realpath(os.path.join(RAIZ, achado[0]["caminho"]))
    if not caminho.startswith(pasta + os.sep) or not os.path.isfile(caminho):
        abort(404)
    return achado[0], caminho


@app.route("/arquivo/<sha>")
def arquivo(sha):
    a, caminho = anexoPorHash(sha)
    midia = a["tipo"].startswith(("image/", "video/", "audio/")) and a["tipo"] != "image/svg+xml"
    resposta = send_file(caminho, mimetype=a["tipo"], as_attachment=not midia, download_name=a["nome"],
                         conditional=True, max_age=86400)
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    return resposta


@app.route("/miniatura/<sha>")
def miniatura(sha):
    """Feita na primeira vez que alguém olha, e guardada. De vídeo, sai do primeiro quadro."""
    a, caminho = anexoPorHash(sha)
    destino = os.path.join(MINIATURAS, a["sha256"] + ".webp")
    if not os.path.exists(destino):
        os.makedirs(MINIATURAS, exist_ok=True)
        temporario = f"{destino}.{os.urandom(4).hex()}.tmp"
        try:
            if a["tipo"].startswith("video/"):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", caminho, "-frames:v", "1",
                                "-vf", "scale='min(640,iw)':-2", "-c:v", "libwebp", "-f", "webp", temporario],
                               check=True, timeout=30, capture_output=True)
            else:
                with Image.open(caminho) as imagem:
                    imagem = ImageOps.exif_transpose(imagem)
                    imagem.thumbnail((640, 640))
                    imagem.convert("RGBA").save(temporario, "WEBP", quality=78)
            os.replace(temporario, destino)
        except (OSError, ValueError, subprocess.SubprocessError, Image.DecompressionBombError) as e:
            if not os.path.exists(destino):  # Outro pedido pode ter feito a mesma miniatura antes.
                app.logger.warning("Sem miniatura para %s: %s", a["caminho"], e)
                abort(404)
        finally:
            if os.path.exists(temporario):
                os.remove(temporario)
    return send_file(destino, mimetype="image/webp", max_age=86400)


if __name__ == "__main__":
    if not os.path.exists(BANCO):
        raise SystemExit("Falta o arquivo.db. Rode antes: python importar.py")
    app.run(host="127.0.0.1", port=5077, threaded=True)
