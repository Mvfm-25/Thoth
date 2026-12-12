# Armazenamento de anexos endereçado por conteúdo, compartilhado por 'thoth.py' e 'Leela.py'.
#
# Cada arquivo é salvo uma única vez, com o SHA-256 do seu conteúdo como nome:
#     anexos/3f/3fa9c2...e1.jpg
# As mensagens no JSON apontam para esse hash. Se o mesmo anexo for postado de novo
# (repost), o arquivo já existe e só a referência é gravada, sem ocupar espaço extra.
# A subpasta com os 2 primeiros caracteres evita dezenas de milhares de arquivos numa pasta só.
#
# Arquivos nunca são apagados daqui: várias mensagens podem apontar para o mesmo hash.
# [mvfm]
#
# Criado : 12/12/2026  ||  Última vez alterado : 12/12/2026

import os
import re
import uuid
import hashlib
import mimetypes

PASTA_ANEXOS = "anexos"
TAMANHO_BLOCO = 1 << 16  # 64 KiB por vez, para não carregar vídeos inteiros na memória.

def extensao(nome_arquivo, tipo=None):
    """Extensão do anexo (com ponto, minúscula), pelo nome ou, na falta dele, pelo content-type."""
    _, ext = os.path.splitext(nome_arquivo or "")
    ext = ext.lower()
    if re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
        return ext
    if tipo:
        adivinhada = mimetypes.guess_extension(tipo.split(";")[0].strip())
        if adivinhada:
            return adivinhada
    return ".bin"

class Armazem:
    def __init__(self, pasta=PASTA_ANEXOS):
        self.pasta = pasta
        self.pasta_tmp = os.path.join(pasta, ".tmp")
        os.makedirs(self.pasta_tmp, exist_ok=True)
        # Índice hash -> caminho dos arquivos que já existem, para reconhecer reposts
        # mesmo quando a extensão difere (ex.: o mesmo arquivo como .jpg e como .jpeg).
        self.indice = {}
        for raiz, pastas, arquivos in os.walk(pasta):
            pastas[:] = [p for p in pastas if p != ".tmp"]
            for nome in arquivos:
                sha = os.path.splitext(nome)[0]
                if re.fullmatch(r"[0-9a-f]{64}", sha):
                    self.indice[sha] = os.path.join(raiz, nome).replace("\\", "/")
        # Estatísticas da execução.
        self.novos = 0
        self.reposts = 0
        self.bytes_novos = 0
        self.bytes_economizados = 0

    def novoTemporario(self):
        """Caminho de um arquivo temporário onde o download é escrito antes de sabermos o hash."""
        return os.path.join(self.pasta_tmp, uuid.uuid4().hex)

    def guarda(self, caminho_tmp, sha, ext):
        """Move o temporário para o armazém, ou o descarta se o conteúdo já existe.
        Devolve o caminho definitivo do arquivo."""
        tamanho = os.path.getsize(caminho_tmp)
        if sha in self.indice:
            os.remove(caminho_tmp)
            self.reposts += 1
            self.bytes_economizados += tamanho
            return self.indice[sha]

        pasta_final = os.path.join(self.pasta, sha[:2])
        os.makedirs(pasta_final, exist_ok=True)
        caminho_final = os.path.join(pasta_final, sha + ext).replace("\\", "/")
        os.replace(caminho_tmp, caminho_final)
        self.indice[sha] = caminho_final
        self.novos += 1
        self.bytes_novos += tamanho
        return caminho_final

    def resumo(self):
        mb = lambda b: b / (1024 * 1024)
        return (f"{self.novos} arquivos novos ({mb(self.bytes_novos):.1f} MB), "
                f"{self.reposts} reposts reaproveitados ({mb(self.bytes_economizados):.1f} MB economizados)")

def novoHash():
    return hashlib.sha256()
