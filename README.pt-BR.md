# Rsync GUI

[English](README.md) · **Português (Brasil)**

Interface gráfica para o **rsync** construída com Python e PyQt6.

## Painel e monitoramento

![Painel com perfis e resultados de exemplo](docs/overview.png)

A tela inicial **Overview** atualiza a cada cinco segundos enquanto estiver visível. A contagem de perfis em uso inclui simulações. Os resultados consideram as últimas 100 execuções reais, inclusive sem perfil. Use **New sync** para abrir o editor. **Schedules → Run now** inicia o serviço salvo uma vez após confirmação, mesmo com o agendamento pausado. Ajustes ainda não salvos no formulário não se aplicam. As notificações usam `notify-send` (pacote opcional `libnotify-bin` no Ubuntu) quando o barramento da sessão estiver disponível.

## Proteção e versões (0.9.3–0.9.6)

![Consulta de arquivos anteriores com retenção de 30 dias](docs/versions.png)

1. Salve um perfil e confira se os dois volumes estão montados. Em **Versions**, selecione o perfil e clique em **Check destination** para testar acesso e espaço livre. Use o caminho físico de um destino existente e gravável.
2. Selecione **Marker only** ou retenção de 7, 15, 30 ou 90 dias. **Apply protection** cria ou verifica `.rsync-gui-id` no destino e registra o dispositivo e o inode da origem local. A falta do marcador ou a troca da origem bloqueia o perfil protegido. Revise e salve os agendamentos existentes novamente, pois a configuração do perfil mudou.
3. **Load versions** mostra a data, a quantidade de arquivos regulares e o tamanho total de cada versão não vazia. O cálculo inclui subpastas e ignora links simbólicos. O espaço ocupado em disco pode variar. Selecione a data, filtre os arquivos regulares e use **Restore a copy** para recuperar o conteúdo em um novo arquivo local fora das pastas sincronizadas. Arquivos existentes são preservados. É possível restaurar mesmo com a origem indisponível.

O **Sync** manual e os agendamentos guardam os arquivos anteriores. Em **Custom settings**, a mesma origem e o mesmo destino (com ou sem barra final) usam a proteção salva e mantêm o modo de cópia ou espelhamento escolhido na tela. Em caso de conflito entre proteções, selecione um perfil. Ao abrir **Versions**, a lista de versões do perfil com retenção é carregada automaticamente. Simulações, arquivos inalterados e arquivos novos não geram cópias anteriores.

**Armazenamento.** O versionamento é opcional. As transferências reais usam `--backup-dir` dentro de `.rsync-gui-versions` no destino para preservar arquivos substituídos ou apagados. Arquivos recém-criados ainda não têm versão anterior. Os nomes do marcador e do arquivo de versões são reservados e ficam fora das transferências. As versões gerenciadas que venceram são removidas após sincronizações versionadas bem-sucedidas. **Marker only** suspende a criação e a limpeza das versões. Perfis com o mesmo destino compartilham o histórico de arquivos. Use a mesma retenção para eles. Mantenha um backup independente em caso de falha do disco.

**Requisitos e limites.** A proteção, consulta e restauração via SSH precisam de Python 3 no servidor Linux. O aplicativo executa um auxiliar isolado via SSH sem instalar um agente. A estimativa usa as estatísticas do rsync quando disponíveis e o GNU stat via SSH. Pode superestimar o espaço temporário necessário e não reserva espaço. O bloqueio por usuário coordena tarefas neste computador com o mesmo caminho local resolvido ou endereço SSH. Outros computadores e aliases SSH diferentes ficam fora do bloqueio. A proteção não detecta um volume incorreto no primeiro cadastro. Versões antigas do aplicativo não reconhecem perfis protegidos ou pastas reservadas. Evite voltar a uma versão anterior com agendamentos ativos.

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

## Histórico e monitoramento

O painel mostra as últimas **100 tentativas** que atendem aos filtros em ordem decrescente de conclusão.
Cada execução gera uma linha, inclusive quando há duas prévias internas. A duração
inclui a validação e o tempo de confirmação. A coluna **Status** distingue cópia,
simulação, transferência parcial, falha e cancelamento. Códigos de erro aparecem
entre parênteses. **Traffic** soma bytes enviados e recebidos pelo rsync. Um traço
indica que o resumo não estava disponível.

Apenas cópias concluídas atualizam os 10 destinos recentes. O histórico mantém
caminhos, horário, opções das caixas de seleção, duração, tráfego e resultado.
Novos registros não incluem o texto livre das opções extras nem a saída do processo.

![Histórico com exemplos de execuções de diferentes origens](docs/history.png)

A aba **History** atualiza a cada cinco segundos enquanto estiver visível. Selecione **Scheduled** e **Issues only** para ver falhas, transferências parciais e cancelamentos. Esses filtros são aplicados antes do limite de 100 linhas. A busca por texto refina as linhas exibidas.

Use o primeiro comando abaixo em um agendador externo. A opção `--scheduled` identifica a origem e inicia a execução imediatamente. Ela não cria agendamentos nem detecta horários perdidos. Para simular, acrescente `--dry-run`.

```bash
rsync-gui run documents --scheduled
rsync-gui logs --origin scheduled --issues --json
rsync-gui logs documents --limit 50 --offset 50
rsync-gui status documents --json
```

Em `status`, o campo `last_status` inclui simulações. Consulte `last_sync_status` para ver a última tentativa real e `last_success` para saber quando ocorreu a última cópia bem-sucedida, considerando todas as origens. Os horários são locais. O bloqueio do perfil indica se há uma execução em andamento. O histórico recebe o registro ao final da execução.

### Armazenamento e atualização

No primeiro acesso ao histórico, a aplicação importa as execuções válidas e os destinos recentes de `~/.config/rsync-gui/config.yaml` para `history.sqlite3` no mesmo diretório, em uma única transação. O YAML original permanece intacto. Os perfis continuam em `profiles.yaml`. Feche versões anteriores antes da atualização. Se voltar a uma versão antiga, novos registros no YAML não serão incorporados automaticamente ao banco já criado.

O banco é criado com permissão `0600` e mantém até 10.000 tentativas. Versões desconhecidas são rejeitadas. Se a migração ignorar dados inválidos, confira o YAML original. Se a gravação falhar, a linha permanece visível na sessão e o resultado da transferência é preservado.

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

**Mirror** exige origem não vazia e destino existente, local ou via SSH. Antes de executar,
confira os volumes montados e a lista nos detalhes da confirmação. A aplicação faz uma
simulação, pede confirmação e repete a simulação. Uma falha, troca de diretório
ou alteração na lista de exclusões bloqueia a operação.
O limite de exclusões da cópia é a quantidade aprovada.

A prévia não congela o sistema de arquivos. Alterações após a última verificação
podem mudar os arquivos afetados. O limite não impede sobrescritas. A comparação
de dispositivo e inode não identifica um volume já desmontado antes da prévia.
Mantenha um backup independente e use **Dry run** para simular sem copiar.

Opções extras aceitas incluem `--checksum`, `--update`, `--ignore-existing`,
`--one-file-system`, `--exclude="My Files"` e `--include=PATTERN`.

### Espelhamento por SSH (0.9.1)

Informe um destino como `usuario@192.0.2.4:/home/usuario/backups/docs/`. Escolha **Mirror** e teste primeiro com **Dry run**. **Review mirror** mostra o endereço remoto, a quantidade de exclusões e os nomes dos arquivos. Expanda os detalhes para conferir a lista completa. No modo manual, **Confirm SSH mirror** autoriza a transferência. A CLI permite simular espelhamentos. A autorização para agendamento é separada.

- Use um servidor Linux confiável com shell POSIX, GNU `stat` e rsync. Configure o acesso SSH sem interação e verifique a chave do servidor antes de usar o aplicativo. Chaves desconhecidas ou alteradas bloqueiam a operação.
- A pasta precisa existir, permitir gravação e ter um caminho sem links simbólicos. O aplicativo verifica dispositivo e inode via SSH e inicia o rsync dentro da pasta conferida. Contas restritas que não permitem essas verificações são incompatíveis.
- Confira a montagem remota e garanta que origem e destino sejam separados, especialmente com aliases SSH ou armazenamento compartilhado. O aplicativo não detecta uma montagem já ausente nem todas as sobreposições entre máquinas. Evite gravações simultâneas durante a revisão e a transferência.

## Testes

Execute `python3 -m unittest discover -s tests -v` na raiz. A integração usa
diretórios temporários. Testes dependentes de rsync ou PyQt6 são ignorados
quando esses componentes não estão disponíveis.

## Perfis e linha de comando

Escolha as pastas e opções e clique em **Save profile…**. Selecione um perfil para carregar os ajustes sem iniciar a sincronização. Ao editar os ajustes, a janela passa para o modo personalizado. Use **Refresh** após alterações pelo terminal. **Remove** apaga apenas os ajustes salvos.

A CLI funciona sem sessão gráfica. Na raiz do repositório, use `python3 -m src` no lugar de `rsync-gui` com Python, PyYAML e rsync instalados. No exemplo abaixo, confira se o destino está montado e revise a simulação antes de executar a cópia.

```bash
rsync-gui save documents "$HOME/Documents" /mnt/backup/Documents
rsync-gui list
rsync-gui show documents
rsync-gui run documents --dry-run
rsync-gui run documents
rsync-gui status documents --json
rsync-gui logs documents --json
```

Use `save --replace` para substituir um perfil ou `remove documents` para removê-lo. O nome começa com uma letra ASCII ou dígito e aceita letras, números, pontos, sublinhados e hífens até 64 caracteres. O arquivo `~/.config/rsync-gui/profiles.yaml` guarda as opções avançadas na íntegra. Evite incluir segredos.

A janela e a CLI permitem uma execução por vez de cada perfil. A simulação vale apenas para aquela execução. Para perfis salvos com `--mirror`, a CLI permite somente `--dry-run`. Revise e confirme as exclusões na janela.

`status` indica se o perfil está em execução e mostra o último resultado registrado. `logs` traz os resumos das últimas 100 execuções que atendem aos filtros por padrão, incluindo simulações. Omita o nome para consultar todos os perfis. Use `--json` com list, show, run, status ou logs. Ao concluir, a CLI retorna o código do rsync. Cancelamentos retornam 130.

## Agendamentos

![Aba Schedules com exemplos de perfis e agendamentos](docs/schedules.png)

Abra **Schedules** pelo aplicativo instalado. Selecione um perfil salvo, escolha o dia e a hora local e clique em **Save schedule**. Revise os caminhos antes de confirmar. A cópia pode sobrescrever arquivos. Confira a montagem dos volumes e teste a autenticação SSH sem interação.

A aba atualiza a cada 10 segundos enquanto estiver visível. Mostra a próxima execução prevista e a última sincronização agendada, sem simulações. **Running** indica que o perfil está em uso por uma execução de qualquer origem. Para ver detalhes, acesse **History → Scheduled**.

O exemplo percorre as operações disponíveis. O último comando apaga o agendamento e mantém o perfil e os arquivos.

```bash
rsync-gui schedule set documents --days weekdays --at 02:00
rsync-gui schedule list --json
rsync-gui schedule pause documents
rsync-gui schedule resume documents
rsync-gui schedule remove documents
```

`set` cria ou substitui um agendamento por perfil e já o ativa. Escolha `daily` (diariamente, padrão), `weekdays` (segunda a sexta) ou um dia de `Mon` a `Sun`. Pausar ou remover mantém as cópias em andamento. Se alterar as configurações do perfil, revise e salve o agendamento novamente para liberar a execução.

Os timers usam `systemctl --user` e o executável instalado. A janela pode ficar fechada. O gerenciador de usuário do systemd precisa estar ativo no horário previsto. Execuções perdidas com o gerenciador desligado não são recuperadas ao entrar na sessão. O aplicativo não ativa o modo de permanência (linger). Os arquivos ficam em `$XDG_CONFIG_HOME/systemd/user` (normalmente `~/.config/systemd/user`). Para investigar uma falha, use `journalctl --user -u rsync-gui-documents.service`.

### Espelhamentos agendados

Selecione um perfil Mirror local ou SSH em **Schedules**, ajuste o horário e escolha **Save schedule**. Confira as duas montagens antes de escolher **Allow scheduled deletions**. O Mirror pode apagar todos os itens extras do destino incluídos pelos filtros, independentemente da quantidade ou do percentual.

Na atualização, os agendamentos de Mirror antigos mostram **Reauthorize**. Selecione cada um e salve novamente para autorizar a mudança. Até lá, as execuções ficam bloqueadas. Salvar ativa o agendamento, então deixe os pausados sem alterações até querer reativá-los. Os agendamentos de cópia continuam iguais.

As duas simulações precisam terminar com sucesso e produzir a mesma lista de exclusões. A execução verifica a identidade da origem e do destino e para se a origem estiver vazia. Via SSH, use o caminho físico e configure o acesso na sessão de usuário do systemd. Passe o mouse sobre **Blocked** em **History** para consultar o motivo ou use `logs --issues --json`. Mantenha backups independentes.

Pelo terminal, use `rsync-gui schedule set documents --days Fri --at 02:00 --allow-mirror`. Para retomar, inclua `--allow-mirror`. A opção `run --scheduled` sozinha não autoriza exclusões.

## Instalação e atualização

Requer Linux, Python 3.10 ou superior e rsync 3.1 ou superior. Instale as dependências pelo gerenciador da sua distribuição. No Ubuntu 24.04, escolha a modalidade desejada.

**Por usuário** (padrão sem sudo). O instalador usa um ambiente virtual por versão e baixa as versões fixadas em `requirements.txt`. O lançador fica em `~/.local/bin/rsync-gui`. Inclua `~/.local/bin` no PATH ou abra pelo menu.

```bash
sudo apt install python3 python3-venv rsync libegl1 libxkbcommon0 libxcb-cursor0
git clone https://github.com/nilsonsmf/rsync-gui.git
cd rsync-gui
bash install.sh --user
```

**Para todos os usuários** (inclusive para atualizar a instalação anterior em `/opt`). Na raiz do repositório, use os pacotes Python do sistema. O instalador não executa pip como root. O comando antigo `sudo bash install.sh` continua funcionando.

```bash
sudo apt install python3 python3-pyqt6 python3-yaml rsync
sudo bash install.sh --system
```

### Atualizar e voltar à versão anterior

Na raiz do repositório, execute `git pull --ff-only origin main` e repita o comando de instalação na mesma modalidade. Cada instalação cria uma nova pasta em `~/.local/share/rsync-gui/releases` ou `/opt/rsync-gui/releases`. A troca do lançador é atômica e ocorre após verificar o rsync e abrir a janela em modo offscreen, com configuração temporária. Feche e reabra o aplicativo para usar a nova versão.

| Operação | Por usuário | Sistema |
| --- | --- | --- |
| Verificar a versão | `~/.local/bin/rsync-gui --version` | `/usr/local/bin/rsync-gui --version` |
| Testar sem copiar arquivos | `~/.local/bin/rsync-gui --check` | `/usr/local/bin/rsync-gui --check` |
| Voltar uma versão | `bash install.sh --user --rollback` | `sudo bash install.sh --system --rollback` |

A reversão exige uma instalação anterior preservada. A versão antiga em `/opt` passa por uma verificação de importação. Configurações e histórico não são revertidos. As versões antigas ocupam espaço até a remoção manual. Se houver duas instalações, use `type -a rsync-gui` para identificar o lançador utilizado.

### Desenvolvimento e pacote wheel

Na raiz do repositório, `bash run.sh` cria `.venv` e atualiza as dependências quando `requirements.txt` muda. Use `bash run.sh --check` para testar sem abrir uma janela visível.

Com pip instalado, execute `python3 -m pip wheel --no-deps -w dist .` para gerar o wheel. O pacote fornece o comando `rsync-gui`. A integração com o menu e a reversão são recursos do instalador.

## Funcionalidades

- Seleção de diretório local (source)
- Input com histórico de destinos recentes (salvo em `~/.config/rsync-gui/history.sqlite3`)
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
├── install.sh             # Entrada do instalador Linux
├── install.py             # Instalação e reversão
├── pyproject.toml         # Empacotamento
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
    │   ├── storage.py          # SQLite (histórico e destinos)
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

Remova os agendamentos antes de desinstalar ou voltar a uma versão sem suporte a timers.

Remova apenas a modalidade que instalou. Os comandos removem todas as versões daquela modalidade e preservam a configuração em `~/.config/rsync-gui`.

Por usuário

```bash
rm -f ~/.local/bin/rsync-gui ~/.local/share/applications/rsync-gui.desktop ~/.local/share/icons/hicolor/scalable/apps/rsync-gui.svg
rm -rf ~/.local/share/rsync-gui
```

Sistema

```bash
sudo rm -f /usr/local/bin/rsync-gui /usr/local/share/applications/rsync-gui.desktop /usr/local/share/icons/hicolor/scalable/apps/rsync-gui.svg
sudo rm -rf /opt/rsync-gui
```

---

> **Disclaimer:** Este projeto foi desenvolvido com assistência de inteligência artificial.
