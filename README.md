# Thoth

Conjunto de scripts Python para **arquivar** um servidor do Discord (mensagens e anexos) e **analisar** o que foi arquivado: uma *word cloud* das palavras mais usadas e um *"Discord Wrapped"* com estatísticas por ano, mês ou usuário.

```
Discord ──thoth.py──► servidor_<id>.json + anexos/ ──┬─► tycho.py ──────────► wordcloud.png
                                                     ├─► DiscordWrapped.py ──► wrapped/wrapped_<ano>.png
                                                     └─► Leela.py ──────────► anexos/  (plano B)
```

| Script | O que faz |
|---|---|
| `thoth.py` | Bot que lê o histórico completo de todos os canais de texto dos servidores em que está, salva tudo em `servidor_<id>.json` e baixa os anexos para `anexos/`. |
| `tycho.py` | Gera a word cloud das 200 palavras mais usadas, ignorando stopwords (PT/EN), links, menções, emojis, bots e comandos de bot. |
| `DiscordWrapped.py` | Recapitulação do servidor por ano, por mês ou por usuário, no console e em gráficos salvos em `wrapped/`. Horários no fuso de Brasília. |
| `Leela.py` | Baixa os anexos a partir de um JSON já existente, como plano B caso o Thoth não os tenha baixado. |
| `armazem.py` | Armazenamento dos anexos por hash do conteúdo, compartilhado pelo Thoth e pelo Leela: cada arquivo é guardado uma vez só, mesmo se for repostado. |
| `bots.py` | Funções auxiliares para identificar mensagens de bots e comandos de bot (usado pelo Tycho e pelo Wrapped). |

## Instalação

Requer Python 3.9 ou superior.

```bash
python -m pip install -r requirements.txt
```

## 1. Coletando um servidor (`thoth.py`)

1. Crie uma aplicação e um bot no [portal de desenvolvedores do Discord](https://discord.com/developers/applications).
2. Na aba **Bot**, ative as *Privileged Gateway Intents* **Message Content Intent** e **Server Members Intent**.
3. Convide o bot para o servidor com permissão de **ler mensagens** e **ver o histórico de mensagens** dos canais que você quer arquivar.
4. Crie um `config.json` na raiz do projeto (ele já está no `.gitignore`, **nunca** o versione):

   ```json
   { "token": "SEU_TOKEN_AQUI" }
   ```

5. Rode:

   ```bash
   python thoth.py
   ```

O bot processa todos os servidores em que está, gera um `servidor_<id>.json` para cada um e encerra sozinho. Servidores grandes podem levar bastante tempo.

Para um teste rápido, dá para limitar o período e o servidor:

```bash
python thoth.py --dias 14 --servidor 410599528178384907
```

Coletas com `--dias` são salvas como `servidor_<id>_ultimos_<N>_dias.json`, para não sobrescrever o arquivo completo (e estão no `.gitignore`).

### Formato do JSON

```json
{
  "id": 410599528178384907,
  "nome": "G.D.M.",
  "canais": [
    {
      "id": 751071067396636672,
      "nome": "geral",
      "mensagens": [
        {
          "id": 1410662523954532504,
          "autor_id": 323896422690979842,
          "autor_nome": "mvfm_",
          "autor_bot": false,
          "conteudo": "texto da mensagem",
          "data": "2025-08-28 16:29:14.553000+00:00",
          "arquivos": [
            {
              "attachment_id": 1410662523954532505,
              "nome_original": "foto.png",
              "url_original": "https://cdn.discordapp.com/...",
              "sha256": "3fa9c2…e1",
              "caminho_local": "anexos/3f/3fa9c2…e1.png",
              "tamanho": 482113,
              "tipo": "image/png",
              "largura": 1080,
              "altura": 720
            }
          ]
        }
      ]
    }
  ]
}
```

- `data` está em UTC.
- `tamanho` está em bytes; `largura` e `altura` só existem para imagens e vídeos. `sha256` e `caminho_local` ficam `null` se o download falhou.
- JSONs gerados por versões antigas do Thoth não têm `autor_bot` e trazem `arquivos` como lista de URLs (`["https://..."]`). Todos os scripts aceitam os formatos antigos.

### Anexos e reposts

Os anexos são guardados pelo **hash SHA-256 do conteúdo**: `anexos/<2 primeiros caracteres>/<sha256>.<ext>`. Se o mesmo arquivo for postado várias vezes (um meme repostado, por exemplo), ele existe **uma única vez** em disco e todas as mensagens apontam para o mesmo `sha256`/`caminho_local`. O nome com que cada pessoa enviou fica em `nome_original`.

- Só cópias idênticas byte a byte são reconhecidas; uma imagem recomprimida ou redimensionada conta como arquivo novo.
- O hash só é conhecido depois do download, então reposts economizam disco, não banda.
- Nunca apague arquivos de `anexos/` à mão: outras mensagens podem apontar para eles.
- A pasta `anexos/` está no `.gitignore`.

> **Sobre links expirados:** os links de anexo do Discord são assinados e expiram em pouco tempo. Por isso o Thoth baixa os anexos **durante a coleta**. O `Leela.py` só consegue baixar anexos cujos links ainda estejam válidos.

### Limitações

- Threads, posts de fórum e chats de canais de voz não são coletados (só `text_channels`).

## 2. Word cloud (`tycho.py`)

```bash
python tycho.py
```

O script pergunta o JSON de entrada e o nome da imagem de saída (ex.: `wordcloud.png`). A lista de stopwords em português fica no topo do arquivo (`STOPWORDS_PT`), e a quantidade de palavras em `MAX_PALAVRAS`.

## 3. Discord Wrapped (`DiscordWrapped.py`)

Uso como biblioteca:

```python
from DiscordWrapped import DiscordWrapped

wrapped = DiscordWrapped('servidor_410599528178384907.json')
wrapped.processar_dados()

wrapped.gerar_wrapped_anual(2024)          # wrapped/wrapped_2024.png
wrapped.gerar_wrapped_mensal(11, 2024)     # wrapped/wrapped_2024_11.png
wrapped.gerar_wrapped_individual('mvfm_')  # só no console
```

Rodar `python DiscordWrapped.py` executa o exemplo do final do arquivo. Os gráficos abrem numa janela (`plt.show()`) e também são salvos em `wrapped/`.

## 4. Baixando anexos depois (`Leela.py`)

```bash
python Leela.py
```

O script pergunta o JSON e baixa para o mesmo armazém por hash (`anexos/`) os anexos que ainda não existem localmente. Depois, **reescreve o JSON** com `sha256` e `caminho_local` dos anexos baixados. Erros 403/404 normalmente indicam link expirado.

## Bots

Mensagens de bots e de webhooks de anúncio são ignoradas pelo Tycho e pelo Wrapped. Nos JSONs novos isso vem do campo `autor_bot`. Nos antigos, de uma lista de bots conhecidos em `bots.py` (`BOTS_CONHECIDOS`): se aparecer um bot novo nas análises, basta acrescentá-lo lá.

## Privacidade

Os JSONs contêm mensagens, nomes e IDs de membros do servidor. Antes de publicar dumps ou imagens geradas a partir deles, lembre-se de que as pessoas do servidor não consentiram com isso.

## Licença

[MIT](LICENSE)
