# Identificação de mensagens de bots e de comandos para bots, compartilhada por 'tycho.py' e 'DiscordWrapped.py'.
#
# JSONs gerados pela versão atual do 'thoth.py' trazem o campo 'autor_bot', que é a fonte confiável.
# JSONs antigos não têm esse campo; para eles usamos uma lista de bots conhecidos e a regra
# dos webhooks de anúncio (canais seguidos aparecem como "Nome do Jogo #canal").
# [mvfm]
#
# Criado : 11/12/2026  ||  Última vez alterado : 11/12/2026

import re

# Bots encontrados nos servidores já coletados. Acrescente aqui se aparecer algum novo.
BOTS_CONHECIDOS = {
    "Octave", "Pancake", "Mantaro", "Rythm", "Jockie Music (3)", "Hydra", "Chip", "Nadeko",
    "esmBot", "Glifbot", "Medal", "Lofi", "Birb", "Viggle", "GenAi", "ChatGPT",
    "AI Image Generator", "Snowball Bot", "Statistics Bot", "Stat Tracker", "Hystats", "Thoth",
    "Yggdrasil",
}

# Comandos de bot: "!play", "-skip", ".np", "->skip", "p!play"...
REGEX_COMANDO = re.compile(r"^(?:\w{1,2}!|->|[!\-./;$?])\w")

def ehBot(mensagem):
    """Diz se a mensagem foi enviada por um bot ou webhook."""
    if "autor_bot" in mensagem:
        return mensagem["autor_bot"]
    nome = mensagem.get("autor_nome", "")
    return nome in BOTS_CONHECIDOS or " #" in nome

def ehComando(conteudo):
    """Diz se o texto é um comando para algum bot (ex: '!play musica')."""
    return bool(REGEX_COMANDO.match(conteudo.strip()))
