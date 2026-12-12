# Lê o histórico completo de todos os canais de texto de todos os servidores em que o bot está,
# salvando as mensagens em 'servidor_<id>.json' e baixando os anexos para 'anexos/'.
# Os anexos são baixados já na coleta porque os links do CDN do Discord expiram.
# Cada anexo é guardado uma única vez, pelo hash do conteúdo (ver 'armazem.py'): reposts só referenciam o arquivo.
#
# Uso:
#   python thoth.py                                  -> histórico completo de todos os servidores
#   python thoth.py --dias 14 --servidor <id>        -> só as últimas 2 semanas de um servidor (teste)
#
# [mvfm]
#
# Criado : 11/11/2025  ||  Última vez Alterado : 12/12/2026

# Colocado assim pq eu estava muito puto com o pip não encontrando o módulo.
try:
    import discord
except Exception:
    import sys
    print("Módulo 'discord' não encontrado. Instale com: python -m pip install -U discord.py")
    sys.exit(1)

import json
import os
import argparse
from datetime import datetime, timedelta, timezone
import aiohttp

from armazem import Armazem, extensao, novoHash, TAMANHO_BLOCO

parser = argparse.ArgumentParser(description="Thoth - arquiva servidores do Discord (mensagens e anexos).")
parser.add_argument("--dias", type=int, help="coleta só as mensagens dos últimos N dias")
parser.add_argument("--servidor", type=int, help="id do único servidor a coletar (padrão: todos)")
ARGS = parser.parse_args()

# Token do bot corrigido. Alcançado pelo portal de desenvolvedores do Discord.
with open('config.json', 'r') as f:
    TOKEN = json.load(f)["token"]

intents = discord.Intents.default()
# Pra conseguir ler a mensagem.
intents.message_content = True
intents.guilds = True
# Pra ver informação dos membros.
intents.members = True

cliente = discord.Client(intents = intents)

# Correção para conseguir de fato os arquivos anexados.
# Vou estar salvando tudo do servidor, basicamente.
armazem = Armazem()

async def baixaAnexo(session, attachment):
    """Baixa o anexo calculando o SHA-256 durante o download e o guarda no armazém.
    Devolve (sha256, caminho_local), ou (None, None) se o download falhar."""
    caminho_tmp = armazem.novoTemporario()
    try:
        async with session.get(attachment.url) as resp:
            if resp.status != 200:
                print(f"Erro {resp.status} ao baixar arquivo: {attachment.url}")
                return None, None
            sha = novoHash()
            with open(caminho_tmp, 'wb') as f_out:
                async for bloco in resp.content.iter_chunked(TAMANHO_BLOCO):
                    sha.update(bloco)
                    f_out.write(bloco)
        sha = sha.hexdigest()
        caminho = armazem.guarda(caminho_tmp, sha, extensao(attachment.filename, attachment.content_type))
        return sha, caminho
    except Exception as e:
        print("Erro ao baixar arquivo:", attachment.url, " - ", e)
        return None, None
    finally:
        # Se algo deu errado no meio, não deixa o temporário para trás.
        if os.path.exists(caminho_tmp):
            os.remove(caminho_tmp)

@cliente.event
async def on_ready():
    print(f'Loggado como:  {cliente.user}')

    # Com --dias, só pega mensagens a partir dessa data (o history vem então da mais antiga para a mais nova).
    desde = datetime.now(timezone.utc) - timedelta(days=ARGS.dias) if ARGS.dias else None

    async with aiohttp.ClientSession() as session:
        for guild in cliente.guilds:
            if ARGS.servidor and guild.id != ARGS.servidor:
                continue
            print(f'Processando servidor: {guild.name} (id: {guild.id}) ')
            dadosServidor ={
                "id" : guild.id,
                "nome" : guild.name,
                "canais" : []
            }
            # Passa por todos canais de texto.
            for canal in guild.text_channels:
                print(f'Processando canal: {canal.name} (id: {canal.id})')
                dadosCanal ={
                    "id" : canal.id,
                    "nome" : canal.name,
                    "mensagens" : []
                }
                try :
                    # Passa por cada mensagem no canal.
                    async for mensagem in canal.history(limit=None, after=desde):

                        arquivos_info = []
                        for attachment in mensagem.attachments:
                            sha, caminho_local = await baixaAnexo(session, attachment)
                            arquivos_info.append({
                                "attachment_id" : attachment.id,
                                "nome_original" : attachment.filename,
                                "url_original" : attachment.url,
                                "sha256" : sha,                 # None se o download falhou.
                                "caminho_local" : caminho_local, # Compartilhado entre reposts do mesmo arquivo.
                                "tamanho" : attachment.size,    # Em bytes.
                                "tipo" : attachment.content_type,
                                "largura" : attachment.width,   # Só imagens e vídeos.
                                "altura" : attachment.height
                            })

                        dadosMensagem = {
                            "id" : mensagem.id,
                            "autor_id" : mensagem.author.id,
                            "autor_nome" : mensagem.author.name,
                            "autor_bot" : mensagem.author.bot, # Permite ignorar bots nas análises.
                            "conteudo" : mensagem.content,
                            "data" : str(mensagem.created_at),
                            "arquivos": arquivos_info # Metadados, não só links agora.
                        }

                        dadosCanal["mensagens"].append(dadosMensagem)
                except discord.Forbidden:
                    print(f'Não tenho permissão para ler o canal: {canal.name} (id: {canal.id})')
                except Exception as e:
                    print(f'Erro ao ler o canal: {canal.name} (id: {canal.id}) - {e}')
                dadosServidor["canais"].append(dadosCanal)
        
            # Salvando tudo coletado em um arquivo JSON adequado.
            # Coletas parciais (--dias) ganham outro nome para não sobrescrever o arquivo completo.
            nomeArquivo = f'servidor_{guild.id}_ultimos_{ARGS.dias}_dias.json' if ARGS.dias else f'servidor_{guild.id}.json'
            with open(nomeArquivo, 'w', encoding='utf-8') as f:
                json.dump(dadosServidor, f, ensure_ascii=False, indent=4)
            print(f'Dados do servidor salvos em: {nomeArquivo}')

    print(f'Anexos: {armazem.resumo()}')
    await cliente.close()

cliente.run(TOKEN)
