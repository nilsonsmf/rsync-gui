# Rsync GUI

[English](README.md) · **Português (Brasil)**

Interface gráfica para o **rsync** construída com Python e PyQt6.

## Primeiros passos

A interface usa inglês por padrão. Os nomes em negrito correspondem aos controles na tela.

![Janela de sincronização com dados de exemplo](docs/sincronizacao.png)

1. Escolha a origem (**Source**) e o destino (**Destination**). Use **Browse** para pastas locais ou digite o destino SSH.
2. **Copy and update** mantém os arquivos extras no destino. **Mirror** também remove os extras e exige confirmação. Os dois modos podem substituir arquivos.
3. Use **Dry run** para ver as mudanças sem alterar arquivos. Para executar, clique em **Sync now** ou **Review mirror**.
4. Em **Advanced options**, configure compressão, arquivos parciais, limite de velocidade e filtros. O número no botão indica quantas opções estão ativas.

Em **History**, pesquise por pasta, data ou resultado. Selecione uma linha e clique em **Reuse folders** para preencher os caminhos em modo de cópia, sem opções avançadas e sem iniciar a operação.

## Progresso global e log

Durante a cópia, a janela exibe o progresso global do rsync, os bytes processados,
a velocidade, o tempo decorrido e a estimativa de tempo restante (ETA). O total
pode mudar enquanto o rsync descobre arquivos. Os bytes processados podem
diferir do tráfego registrado no histórico.

A barra permanece indeterminada durante a prévia e até a primeira medição.
Somente uma cópia concluída com sucesso chega a 100%. Uma simulação não
contabiliza progresso real. Quando a linha de resumo informa duração em vez
de tempo restante, o painel mostra um traço no campo ETA.

A interface agrupa as atualizações a cada 100 ms e mantém até 5.000 linhas
recentes. Os valores de progresso ficam no painel, separados dos nomes de
arquivos, avisos e erros. **Copy log** copia o texto exibido e **Clear**
limpa a visualização sem alterar o histórico de operações.

## Histórico e recuperação do YAML

O painel mostra as últimas **100 tentativas** em ordem decrescente de conclusão.
Cada execução gera uma linha, inclusive quando há duas prévias internas. A duração
inclui a validação e o tempo de confirmação. A coluna **Status** distingue cópia,
simulação, transferência parcial, falha e cancelamento. Códigos de erro aparecem
entre parênteses. **Traffic** soma bytes enviados e recebidos pelo rsync. Um traço
indica que o resumo não estava disponível.

Apenas cópias concluídas atualizam os 10 destinos recentes. O histórico mantém
caminhos, horário, opções das caixas de seleção, duração, tráfego e resultado.
Novos registros não incluem o texto livre das opções extras nem a saída do processo.

O arquivo `~/.config/rsync-gui/config.yaml` é atualizado por substituição atômica
com permissões `0600`. Um bloqueio coordena instâncias simultâneas. O formato
anterior é convertido na próxima gravação. Simulações antigas com o prefixo
`-avh --progress --dry-run` são reclassificadas. Os demais registros preservam
o resultado original.

Se houver dados inválidos, a aplicação carrega os registros válidos e preserva
os bytes originais em `config.yaml.corrupt-*` antes de gravar. Erros de sintaxe
podem impedir a leitura de todo o histórico. Versões desconhecidas não são
sobrescritas. Se a gravação falhar, confira o aviso no log. A linha permanece
visível na sessão e o resultado da transferência é preservado.

## Cancelamento e recuperação

No Linux, **Stop** interrompe a prévia ou a transferência em andamento. O
aplicativo envia SIGINT ao grupo local do rsync, aguarda um segundo, envia
SIGTERM e aguarda mais um segundo antes de usar SIGKILL. A janela continua
respondendo durante a espera. Para fechar durante uma operação, confirme a
interrupção ou selecione **Keep running** para manter a cópia em andamento.

**Cancelled** indica que a operação foi interrompida. Arquivos já copiados
ou excluídos permanecem alterados. O controle de processos abrange o grupo
local, incluindo o cliente SSH que permaneça nesse grupo. Ele não confirma o
encerramento de processos remotos. Uma chamada de sistema bloqueada em disco
ou rede pode adiar o encerramento.

Os códigos 23, 24 e 25 em cópias reais indicam transferência parcial. Confira
o log e corrija a causa antes de tentar novamente.

## Segurança operacional

A origem deve ser um diretório local absoluto. O aplicativo copia seu **conteúdo**.
Use um destino local absoluto ou `[usuario@]host:/diretorio` para cópias via SSH
com autenticação já configurada. O caminho remoto aceita letras ASCII, números,
pontos, barras, hífens e sublinhados. Diretórios locais sobrepostos e destinos
na raiz são bloqueados.

**Mirror** exige origem não vazia e destino local existente. Antes de executar,
confira os volumes montados e a lista nos detalhes da confirmação. A aplicação faz uma
simulação, pede confirmação e repete a simulação. Uma falha, troca de diretório,
alteração na lista de exclusões ou mais de 1.000 exclusões bloqueia a operação.
O limite de exclusões da cópia é a quantidade aprovada.

A prévia não congela o sistema de arquivos. Alterações após a última verificação
podem mudar os arquivos afetados. O limite não impede sobrescritas. A comparação
de dispositivo e inode não identifica um volume já desmontado antes da prévia.
Mantenha um backup independente e use **Dry run** para simular sem copiar.

Opções extras aceitas incluem `--checksum`, `--update`, `--ignore-existing`,
`--one-file-system`, `--exclude="My Files"` e `--include=PATTERN`.

## Testes

Execute `python3 -m unittest discover -s tests -v` na raiz. A integração usa
diretórios temporários. Testes dependentes de rsync ou PyQt6 são ignorados
quando esses componentes não estão disponíveis.

## Requisitos

- Python 3.10+
- rsync 3.1 ou superior instalado no sistema (`sudo apt install rsync`)

## Instalação

```bash
git clone https://github.com/nilsonsmf/rsync-gui.git rsync-gui
cd rsync-gui
chmod +x install.sh
sudo ./install.sh
```

**Atenção ao atualizar.** O instalador remove a versão anterior de `/opt/rsync-gui/` antes de criar o novo ambiente virtual.

O `install.sh` copia a aplicação para `/opt/rsync-gui/`, instala as dependências
de sistema (rsync, python3, pip), cria o ambiente virtual, e gera:

- Lançador em `/usr/local/bin/rsync-gui`
- Atalho no menu de aplicações (`.desktop`)
- Ícone SVG

Após a instalação, execute com:

```bash
rsync-gui
```

## Execução sem instalação (desenvolvimento)

```bash
chmod +x run.sh
./run.sh
```

O script `run.sh` cria automaticamente um ambiente virtual (`.venv`),
instala as dependências (PyQt6, PyYAML) e inicia a aplicação.

## Funcionalidades

- Seleção de diretório local (source)
- Input com histórico de destinos recentes (salvo em `~/.config/rsync-gui/config.yaml`)
- Opções personalizáveis:
  - Simular (`--dry-run`)
  - Espelhar (`--delete`)
  - Compressão (`-z`)
  - Manter arquivos parciais (`--partial`)
  - Limite de velocidade (`--bwlimit`)
  - Opções extras validadas
- Progresso global com velocidade e estimativa de tempo restante
- Log em tempo real com as 5.000 linhas mais recentes
- Botão para cancelar a transferência
- Histórico das últimas 100 tentativas, incluindo simulações, falhas e cancelamentos
- Tratamento de erros (rsync não encontrado, código de saída, etc.)
- Tema escuro

## Estrutura do projeto

```
rsync-gui/
├── install.sh             # Instalação no sistema (Linux)
├── run.sh                 # Execução local (desenvolvimento)
├── requirements.txt       # PyQt6, PyYAML
├── icons/
│   └── rsync-gui.svg      # Ícone SVG
└── src/
    ├── __init__.py
    ├── __main__.py        # Entry point
    ├── app.py             # Bootstrap da aplicação Qt
    ├── core/
    │   ├── config.py      # Modelo RsyncConfig (dataclass)
    │   ├── progress_parser.py  # Métricas de progresso e fila de saída
    │   ├── job.py              # Estados e códigos de saída
    │   ├── preview.py          # Prévia e revalidação das exclusões
    │   ├── process.py          # Supervisão do grupo de processos
    │   ├── rsync_worker.py     # QThread para execução assíncrona do rsync
    │   ├── storage.py          # Persistência YAML (histórico, destinos)
    │   └── theme.py            # Dark theme (Fusion + QPalette + QSS)
    └── ui/
        ├── destination_selector.py  # QComboBox com histórico de destinos
        ├── directory_selector.py    # Seletor de diretório com Browse
        ├── history_panel.py         # Tabela das últimas 100 tentativas
        ├── icons.py                 # Ícones da interface
        ├── options_panel.py         # Painel de opções do rsync
        ├── progress_panel.py        # Barra de progresso + log
        └── main_window.py           # Janela principal
```

## Princípios de design

- **SOLID**: single responsibility (cada classe tem um propósito único),
  open/closed, segregação de interface
- **Modular**: componentes desacoplados e reutilizáveis
- **Clean Code**: nomes expressivos, funções pequenas, sem comentários

## Opção padrão do rsync

- `-av --info=progress2 --no-human-readable --out-format="File: %n%L"` (resumo em bytes, formatado no histórico)

## Personalização

Para adicionar opções fixas ao rsync, edite `DEFAULT_RSYNC_OPTIONS`
em `src/core/config.py`.

## Desinstalação

```bash
sudo rm -rf /opt/rsync-gui /usr/local/bin/rsync-gui /usr/local/share/applications/rsync-gui.desktop /usr/local/share/icons/hicolor/scalable/apps/rsync-gui.svg
```

---

> **Disclaimer:** Este projeto foi desenvolvido com assistência de inteligência artificial.
