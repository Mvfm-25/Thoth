# Script para baixar diretamente os arquivos anexados nas mensagens do dump JSON gerado pelo 'Thoth'.
# Criando isso agora pois estava muito chato clicar em um link para o arquivo e descobrir que o link foi expirado.
#
# Atenção: os links do CDN do Discord são assinados e expiram (parâmetros 'ex', 'is' e 'hm' da URL).
# Este script só consegue baixar anexos cujos links ainda são válidos, por isso ele é um plano B:
# o caminho principal é o próprio 'thoth.py' baixar os anexos no momento da coleta.
#
# Os arquivos vão para o mesmo armazém por hash do Thoth ('armazem.py'), e o JSON é atualizado
# com 'sha256' e 'caminho_local' de cada anexo baixado.
#
# Aceita os três formatos do campo 'arquivos':
#   - antigo:        ["https://cdn.discordapp.com/...", ...]
#   - intermediário: [{"url_original": "...", "caminho_local": "anexos/servidor_x/canal_y/..."}, ...]
#   - atual:         [{"url_original": "...", "sha256": "...", "caminho_local": "anexos/3f/3fa9...jpg", ...}, ...]
# [mvfm]
#
# Criado : 13/11/2025  ||  Última vez alterado : 12/12/2026

import os
import json
import shutil
import requests

from armazem import Armazem, extensao, novoHash, TAMANHO_BLOCO

def normalizaArquivo(arquivo):
    # Converte qualquer formato para o dicionário atual (o formato antigo só tinha a URL).
    if not isinstance(arquivo, dict):
        arquivo = {"url_original": arquivo}
    # Sem o nome original, tira do link (é dele que sai a extensão do arquivo salvo).
    if not arquivo.get("nome_original") and arquivo.get("url_original"):
        arquivo["nome_original"] = arquivo["url_original"].split("/")[-1].split("?")[0]
    return arquivo

def guardaLocal(armazem, caminho):
    # Arquivo já baixado pelo Thoth intermediário (fora do armazém): copia para o armazém pelo hash.
    sha = novoHash()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(TAMANHO_BLOCO), b""):
            sha.update(bloco)
    caminho_tmp = armazem.novoTemporario()
    shutil.copyfile(caminho, caminho_tmp)
    sha = sha.hexdigest()
    return sha, armazem.guarda(caminho_tmp, sha, extensao(caminho))

def baixaUrl(armazem, url, nome_original, tipo):
    # Baixa em blocos calculando o hash. Devolve (sha256, caminho) ou (None, None).
    caminho_tmp = armazem.novoTemporario()
    try:
        resp = requests.get(url, timeout=15, stream=True)
        if resp.status_code != 200:
            # 404/403 aqui normalmente significa link expirado.
            print(f"Erro {resp.status_code} ao baixar {nome_original} (link provavelmente expirado)")
            return None, None
        sha = novoHash()
        with open(caminho_tmp, "wb") as f_out:
            for bloco in resp.iter_content(TAMANHO_BLOCO):
                sha.update(bloco)
                f_out.write(bloco)
        sha = sha.hexdigest()
        return sha, armazem.guarda(caminho_tmp, sha, extensao(nome_original, tipo))
    except Exception as e:
        print(f"Erro ao baixar {nome_original}: {e}")
        return None, None
    finally:
        if os.path.exists(caminho_tmp):
            os.remove(caminho_tmp)

def baixaAnexos(caminhoJson):
    if not os.path.exists(caminhoJson):
        print(f"Arquivo '{caminhoJson}' não encontrado.")
        return

    with open(caminhoJson, "r", encoding="utf-8") as f:
        dados = json.load(f)

    # Caso o JSON seja um único servidor (não lista)
    # Aqui caso 'Thoth' seja incluído em outros servidores futuramente.
    servidores = [dados] if isinstance(dados, dict) else dados

    armazem = Armazem()
    pulados, erros, alterados = 0, 0, 0

    for servidor in servidores:
        print(f"\n=== Servidor: {servidor.get('nome', servidor.get('id'))} ===")

        for canal in servidor.get("canais", []):
            print(f"\n-> Canal: {canal.get('nome', canal.get('id'))}")

            for mensagem in canal.get("mensagens", []):
                arquivos = [normalizaArquivo(a) for a in mensagem.get("arquivos", [])]
                mensagem["arquivos"] = arquivos

                for arquivo in arquivos:
                    caminho = arquivo.get("caminho_local")

                    # Já está no armazém: nada a fazer.
                    if arquivo.get("sha256") and caminho and os.path.exists(caminho):
                        pulados += 1
                        continue

                    if caminho and os.path.exists(caminho):
                        sha, caminho = guardaLocal(armazem, caminho)
                    elif arquivo.get("url_original"):
                        sha, caminho = baixaUrl(armazem, arquivo["url_original"],
                                                arquivo.get("nome_original", ""), arquivo.get("tipo"))
                    else:
                        continue

                    if sha is None:
                        erros += 1
                        continue
                    arquivo["sha256"] = sha
                    arquivo["caminho_local"] = caminho
                    alterados += 1

    # Só reescreve o JSON se algum anexo passou a ter arquivo local.
    if alterados:
        with open(caminhoJson, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=4)
        print(f"\nJSON atualizado com {alterados} anexos locais: {caminhoJson}")

    print(f"\nConcluído: {armazem.resumo()}; {pulados} já existentes, {erros} com erro.")

if __name__ == "__main__":
    print("Leela - Baixador de anexos do Thoth.")
    print("[mvfm] - 2025\n")
    nome_arquivo = input("Digite o nome do arquivo JSON gerado pelo Thoth (ex: servidor_123456789.json): ").strip()
    baixaAnexos(nome_arquivo)
