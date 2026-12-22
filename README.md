# Rsync GUI

Interface gráfica para o **rsync** construída com Python e PyQt6.

## 0.3.0-dev — cancelamento e recuperação

No Linux, **Stop** interrompe a prévia ou a transferência em andamento. O
aplicativo envia SIGINT ao grupo local do rsync, aguarda um segundo, envia
SIGTERM e aguarda mais um segundo antes de usar SIGKILL. A janela continua
respondendo durante a espera. Para fechar durante uma operação, confirme a
interrupção ou selecione **Cancel** para manter a cópia em andamento.

**Cancelled** indica que a operação foi interrompida. Arquivos já copiados
ou excluídos permanecem alterados. O controle de processos abrange o grupo
local, incluindo o cliente SSH que permaneça nesse grupo. Ele não confirma o
encerramento de processos remotos. Uma chamada de sistema bloqueada em disco
ou rede pode adiar o encerramento.

Os códigos 23, 24 e 25 em cópias reais indicam transferência parcial. Confira
o log e corrija a causa antes de tentar novamente. Somente cópias com saída
zero entram no histórico.

## Segurança operacional

A origem deve ser um diretório local absoluto. O aplicativo copia seu **conteúdo**.
Use um destino local absoluto ou `[usuario@]host:/diretorio` para cópias via SSH
com autenticação já configurada. O caminho remoto aceita letras ASCII, números,
pontos, barras, hífens e sublinhados. Diretórios locais sobrepostos e destinos
na raiz são bloqueados.

**Delete** exige origem não vazia e destino local existente. Antes de executar,
confira os volumes montados e a lista em **Show Details**. A aplicação faz uma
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
- rsync instalado no sistema (`sudo apt install rsync`)

## Instalação

```bash
git clone https://github.com/nilsonsmf/rsync-gui.git rsync-gui
cd rsync-gui
chmod +x install.sh
sudo ./install.sh
```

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
  - Dry run (`--dry-run`)
  - Delete (`--delete`)
  - Compress (`-z`)
  - Keep partial (`--partial`)
  - Bandwidth limit (`--bwlimit`)
  - Opções extras validadas
- Barra de progresso (parse da saída `--progress` do rsync)
- Log completo da execução em tempo real
- Botão para cancelar a transferência
- Histórico das últimas 5 cópias concluídas (timestamp, diretórios, dados trafegados, duração)
- Tratamento de erros (rsync não encontrado, código de saída, etc.)
- Dark theme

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
    │   ├── progress_parser.py  # Parse de porcentagem da saída do rsync
    │   ├── job.py              # Estados e códigos de saída
    │   ├── preview.py          # Prévia e revalidação das exclusões
    │   ├── process.py          # Supervisão do grupo de processos
    │   ├── rsync_worker.py     # QThread para execução assíncrona do rsync
    │   ├── storage.py          # Persistência YAML (histórico, destinos)
    │   └── theme.py            # Dark theme (Fusion + QPalette + QSS)
    └── ui/
        ├── destination_selector.py  # QComboBox com histórico de destinos
        ├── directory_selector.py    # Seletor de diretório com Browse
        ├── history_panel.py         # Tabela dos últimos 5 jobs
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

- `-avh --progress` (arquivos, recursivo, verbose, human-readable, progresso)

## Personalização

Para adicionar opções fixas ao rsync, edite `DEFAULT_RSYNC_OPTIONS`
em `src/core/config.py`.

## Desinstalação

```bash
sudo rm -rf /opt/rsync-gui /usr/local/bin/rsync-gui /usr/local/share/applications/rsync-gui.desktop /usr/local/share/icons/hicolor/scalable/apps/rsync-gui.svg
```

---

> **Disclaimer:** Este projeto foi desenvolvido com assistência de inteligência artificial.
