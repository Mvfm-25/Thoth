# Primeira implementação de 'tycho.py'.
# Sua única função essencialmente é ler do arquivo gerado pelo 'thoth.py' para criar uma word cloud das 200 palavras mais frequentemente usadas no servidor selecionado.
#
# [mvfm]
#
# Criado : 11/11/2025  ||  Última vez alterado : 11/12/2026

import json
from collections import Counter
from wordcloud import WordCloud, STOPWORDS
import matplotlib.pyplot as plt
import re
import os
from bots import ehBot, ehComando

# Quantidade de palavras exibidas na nuvem.
MAX_PALAVRAS = 200

# Palavras muito comuns (artigos, preposições, pronomes...) que dominariam a nuvem sem dizer nada.
# 'STOPWORDS' da biblioteca cobre o inglês; o português é listado aqui.
STOPWORDS_PT = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "num", "numa", "por", "pra", "pro", "para", "pelo", "pela",
    "com", "sem", "e", "ou", "mas", "que", "se", "é", "foi", "ser", "ter", "tem", "tá", "ta",
    "eu", "tu", "ele", "ela", "nós", "vc", "vcs", "você", "vocês", "eles", "elas", "me", "te",
    "meu", "minha", "seu", "sua", "isso", "isto", "esse", "essa", "este", "esta", "aquilo",
    "aquele", "aquela", "ao", "aos", "à", "às", "já", "não", "nao", "sim", "só", "so", "mais",
    "muito", "também", "tambem", "quando", "como", "onde", "porque", "pq", "q", "lá", "aí",
    "ai", "aqui", "então", "entao", "vai", "vou", "estar", "está", "esta", "estou", "era",
    "tipo", "mesmo", "ainda", "até", "ate", "nem", "lhe", "dele", "dela", "nesse", "nessa",
}
STOPWORDS_TODAS = STOPWORDS_PT | {p.lower() for p in STOPWORDS}

def limpaTexto(texto):
    # Remove links, emojis e caracteres especiais
    texto = re.sub(r"http\S+", "", texto)  # Remove links
    texto = re.sub(r"<@[!&]?\d+>", "", texto)  # Remove menções do Discord (<@123456789>)
    texto = re.sub(r"<#\d+>", "", texto)  # Remove menções de canal (<#123456789>)
    texto = re.sub(r"<a?:\w+:\d+>", "", texto)  # Remove emojis customizados (<:nome:123456789>)
    texto = re.sub(r"[^A-Za-zÀ-ÿ0-9\s]", "", texto)  # Remove símbolos e emojis
    texto = texto.lower().strip()
    return texto

def geraWordCloud(caminhoJson, caminhoSaida="wordcloud.png"):
    if not os.path.exists(caminhoJson):
        print(f"Arquivo '{caminhoJson}' não encontrado.")
        return

    with open(caminhoJson, 'r', encoding='utf-8') as arquivo:
        dados = json.load(arquivo)

    mensagens = []
    for canal in dados.get("canais", []):
        for mensagem in canal.get("mensagens", []):
            # Ignora mensagens de bots e webhooks (ver 'bots.py').
            if ehBot(mensagem):
                continue
            conteudo = mensagem.get("conteudo", "").strip()
            # Ignora mensagens vazias e comandos de bot (ex: "!play", "->skip").
            if conteudo and not ehComando(conteudo):
                mensagens.append(conteudo)

    if not mensagens:
        print("Nenhuma mensagem com conteúdo encontrada no arquivo JSON.")
        return

    # Junta tudo encontrado e limpa
    textoCompleto = " ".join(mensagens)
    textoCompleto = limpaTexto(textoCompleto)

    # Separa novamente pra contar as frequências de cada palavra
    # Descarta stopwords, números soltos e palavras de uma letra.
    palavras = [p for p in textoCompleto.split()
                if p not in STOPWORDS_TODAS and not p.isdigit() and len(p) > 1]
    freq = Counter(palavras)

    if not freq:
        print("Nenhuma palavra encontrada após limpeza de texto.")
        return

    # Cria a WordCloud
    wordCloud = WordCloud(
        width=1200,
        height=800,
        background_color="black",
        colormap="rainbow",
        max_words=MAX_PALAVRAS
    ).generate_from_frequencies(freq)

    # Exibe e salva
    plt.figure(figsize=(12, 8))
    plt.imshow(wordCloud, interpolation="bilinear")
    plt.axis("off")
    plt.tight_layout()
    plt.savefig(caminhoSaida, dpi=300)
    plt.close()

    print("Word Cloud criada em:", caminhoSaida)

if __name__ == "__main__":
    print("Tycho - Gerador de Word Cloud.")
    print("[mvfm] - 2025\n")
    nome_arquivo = input("Digite o nome do arquivo JSON gerado pelo Thoth (ex: servidor_123456789.json): ").strip()
    nome_resultado = input("Digite o nome do arquivo de saída para a Word Cloud (ex: wordcloud.png): ").strip()
    geraWordCloud(nome_arquivo, nome_resultado)
