# Recupera os GIFs que só existem como link nas mensagens (Tenor), já que o Thoth só baixa anexos.
# Para cada link, lê a página do GIF, acha o endereço da mídia e a baixa para 'anexos/', pelo
# mesmo armazém por hash dos anexos (ver 'armazem.py'). Prefere o MP4, bem mais leve que o GIF.
#
# O resultado fica em 'gifs_links.json' (link -> arquivo local). O JSON do servidor não é alterado.
# Pode ser interrompido e rodado de novo: links já resolvidos ou que sumiram não são pedidos outra vez.
#
# Klipy: o site exige verificação de navegador (Cloudflare), então esses links só são registrados
# como 'bloqueado'. O caminho para eles é o coletor guardar os embeds das mensagens.
#
# Uso (da raiz do Thoth, como o thoth.py):
#   python resolver_gifs.py --amostra 10            -> 10 links sorteados, para testar
#   python resolver_gifs.py                         -> todos os links ainda não resolvidos
#
# [mvfm]
#
# Criado : 12/12/2026  ||  Última vez alterado : 12/12/2026

import argparse
import html
import json
import os
import random
import re
import time
from datetime import datetime
from urllib.parse import urlsplit

import requests

from armazem import Armazem, TAMANHO_BLOCO, extensao, novoHash

SAIDA = "gifs_links.json"
TAMANHO_MAXIMO = 40 * 1024 * 1024  # Nenhum GIF de verdade passa disso; acima, algo está errado.
# Identificação genérica: sem nome nem contato de ninguém.
CABECALHOS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/130 Safari/537.36"}

REGEX_LINK = re.compile(r"https?://[^\s<>]+")
# Só os sites de GIF são pedidos; qualquer outro endereço é ignorado, inclusive em redirecionamentos.
HOST_TENOR = re.compile(r"(?:[\w-]+\.)?tenor\.com")
HOST_KLIPY = re.compile(r"(?:[\w-]+\.)?klipy\.com")


def limpaLink(url):
    """Tira o que o texto da mensagem grudou no fim do link: pontuação e o '>' de <link>."""
    url = url.rstrip(">")
    while url and url[-1] in ".,;:!?'\"*_~" or (url.endswith(")") and url.count("(") < url.count(")")):
        url = url[:-1]
    return url


def hostDe(url):
    return (urlsplit(url).hostname or "").lower()


def linksDoServidor(caminho_json):
    """Todos os links de Tenor e Klipy, uma vez cada, com quantas vezes aparecem."""
    with open(caminho_json, encoding="utf-8") as f:
        servidor = json.load(f)
    vezes = {}
    for canal in servidor["canais"]:
        for m in canal["mensagens"]:
            for url in REGEX_LINK.findall(m.get("conteudo") or ""):
                url = limpaLink(url)
                if HOST_TENOR.fullmatch(hostDe(url)) or HOST_KLIPY.fullmatch(hostDe(url)):
                    vezes[url] = vezes.get(url, 0) + 1
    return vezes


def metas(pagina):
    """As tags <meta property|name=... content=...> da página, na ordem em que aparecem."""
    achadas = []
    for tag in re.findall(r"<meta\b[^>]*>", pagina):
        nome = re.search(r'(?:property|name)="([^"]+)"', tag)
        conteudo = re.search(r'content="([^"]*)"', tag)
        if nome and conteudo:
            achadas.append((nome.group(1), html.unescape(conteudo.group(1))))
    return achadas


def midiaDaPagina(pagina):
    """Escolhe o arquivo do GIF na página do Tenor: o primeiro og:video em MP4 ou, sem ele, o og:image.
    Devolve (url, largura, altura), ou None."""
    tags = metas(pagina)
    escolhida, prefixo = None, None
    for i, (nome, valor) in enumerate(tags):
        if nome == "og:video" and valor.split("?")[0].endswith(".mp4"):
            escolhida, prefixo, inicio = valor, "og:video", i
            break
    if escolhida is None:
        for i, (nome, valor) in enumerate(tags):
            if nome == "og:image":
                escolhida, prefixo, inicio = valor, "og:image", i
                break
    if escolhida is None:
        return None
    # As dimensões vêm logo depois da própria tag de mídia.
    largura = altura = None
    for nome, valor in tags[inicio + 1:]:
        if nome == prefixo:
            break
        if nome == prefixo + ":width" and valor.isdigit():
            largura = int(valor)
        if nome == prefixo + ":height" and valor.isdigit():
            altura = int(valor)
    return escolhida, largura, altura


def baixa(sessao, armazem, url):
    """Baixa a mídia calculando o SHA-256 no caminho e a guarda no armazém.
    Devolve (sha256, caminho_local, tipo, tamanho)."""
    if not HOST_TENOR.fullmatch(hostDe(url)):
        raise ValueError(f"mídia fora do Tenor: {hostDe(url)}")
    caminho_tmp = armazem.novoTemporario()
    try:
        with sessao.get(url, stream=True, timeout=30) as resp:
            resp.raise_for_status()
            if not HOST_TENOR.fullmatch(hostDe(resp.url)):
                raise ValueError(f"redirecionou para fora do Tenor: {hostDe(resp.url)}")
            tipo = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
            if not tipo.startswith(("video/", "image/")):
                raise ValueError(f"não é mídia: {tipo or 'sem tipo'}")
            sha, tamanho = novoHash(), 0
            with open(caminho_tmp, "wb") as f:
                for bloco in resp.iter_content(TAMANHO_BLOCO):
                    tamanho += len(bloco)
                    if tamanho > TAMANHO_MAXIMO:
                        raise ValueError("arquivo grande demais")
                    sha.update(bloco)
                    f.write(bloco)
        sha = sha.hexdigest()
        nome = urlsplit(url).path.rsplit("/", 1)[-1]
        return sha, armazem.guarda(caminho_tmp, sha, extensao(nome, tipo)), tipo, tamanho
    finally:
        if os.path.exists(caminho_tmp):
            os.remove(caminho_tmp)


def resolve(sessao, armazem, url):
    """Resolve um link. Devolve o registro que vai para o gifs_links.json."""
    registro = {"quando": datetime.now().isoformat(timespec="seconds")}
    host = hostDe(url)
    if HOST_KLIPY.fullmatch(host):
        return {**registro, "estado": "bloqueado", "motivo": "Klipy exige verificação de navegador"}

    if host == "tenor.com" and urlsplit(url).path.startswith("/view/"):
        resp = sessao.get(url, timeout=30)
        if resp.status_code in (404, 410):
            return {**registro, "estado": "sumiu", "motivo": f"HTTP {resp.status_code}"}
        resp.raise_for_status()
        if not HOST_TENOR.fullmatch(hostDe(resp.url)):
            raise ValueError(f"redirecionou para fora do Tenor: {hostDe(resp.url)}")
        achada = midiaDaPagina(resp.text)
        if achada is None:
            return {**registro, "estado": "sumiu", "motivo": "página sem mídia"}
        midia, largura, altura = achada
    else:
        # Link direto para o arquivo (media.tenor.com/..., c.tenor.com/..., tenor.com/xyz.gif).
        midia, largura, altura = url, None, None

    try:
        sha, caminho, tipo, tamanho = baixa(sessao, armazem, midia)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in (403, 404, 410):
            return {**registro, "estado": "sumiu", "motivo": f"HTTP {e.response.status_code} na mídia"}
        raise
    return {**registro, "estado": "ok", "midia_url": midia, "sha256": sha, "caminho_local": caminho,
            "tipo": tipo, "tamanho": tamanho, "largura": largura, "altura": altura}


def main():
    ap = argparse.ArgumentParser(description="Baixa os GIFs do Tenor que só existem como link nas mensagens.")
    ap.add_argument("--json", default="servidor_410599528178384907.json", help="JSON do servidor coletado")
    ap.add_argument("--amostra", type=int, help="resolve só N links sorteados (teste)")
    ap.add_argument("--semente", type=int, default=25, help="semente do sorteio da amostra")
    ap.add_argument("--pausa", type=float, default=1.0, help="segundos entre um link e outro")
    ap.add_argument("--refazer-erros", action="store_true", help="tenta de novo os links que deram erro")
    args = ap.parse_args()

    vezes = linksDoServidor(args.json)
    feitos = {}
    if os.path.exists(SAIDA):
        with open(SAIDA, encoding="utf-8") as f:
            feitos = json.load(f)
    finais = {"ok", "sumiu", "bloqueado"} | (set() if args.refazer_erros else {"erro"})
    pendentes = sorted(u for u in vezes if feitos.get(u, {}).get("estado") not in finais)
    if args.amostra:
        pendentes = random.Random(args.semente).sample(pendentes, min(args.amostra, len(pendentes)))
    print(f"{len(vezes)} links de GIF no JSON, {len(feitos)} já registrados, {len(pendentes)} a resolver agora.")

    armazem = Armazem()
    sessao = requests.Session()
    sessao.headers.update(CABECALHOS)
    contagem = {}
    try:
        for i, url in enumerate(pendentes, 1):
            try:
                registro = resolve(sessao, armazem, url)
            except (requests.RequestException, ValueError, OSError) as e:
                registro = {"quando": datetime.now().isoformat(timespec="seconds"),
                            "estado": "erro", "motivo": str(e)[:200]}
            registro["vezes"] = vezes[url]
            feitos[url] = registro
            contagem[registro["estado"]] = contagem.get(registro["estado"], 0) + 1
            detalhe = (f"{registro['tipo']}, {registro['tamanho'] // 1024} kB" if registro["estado"] == "ok"
                       else registro.get("motivo", ""))
            print(f"[{i}/{len(pendentes)}] {registro['estado']:9} {url}  ({detalhe})")
            if HOST_TENOR.fullmatch(hostDe(url)) and i < len(pendentes):
                time.sleep(args.pausa)  # Educação com o site: um pedido por vez, sem pressa.
    finally:
        # Grava mesmo se interrompido (Ctrl+C), num temporário trocado de uma vez, para nunca ficar pela metade.
        with open(SAIDA + ".tmp", "w", encoding="utf-8") as f:
            json.dump(feitos, f, ensure_ascii=False, indent=1)
        os.replace(SAIDA + ".tmp", SAIDA)
    print("Resultado:", ", ".join(f"{n} {e}" for e, n in sorted(contagem.items())) or "nada a fazer")
    print("Armazém:", armazem.resumo())


if __name__ == "__main__":
    main()
